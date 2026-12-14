"""WBS 4.6 入庫後驗證腳本（etl/verify_post_load.py）單元測試。"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from etl.verify_post_load import main, mask_db_url, run_audit


def _write_csv(path: Path, headers: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(headers)
        w.writerows(rows)


def _build_valid_fixture(root: Path) -> Path:
    """建立一組最小且 100% 符合 db/schema.sql v2.2 的 12 檔合成資料。"""
    _write_csv(root / "core/agency.csv", ["agency_code", "agency_name"], [["3.79.1", "範例市政府資訊局"]])
    _write_csv(
        root / "core/tender_case.csv",
        [
            "agency_code",
            "case_no",
            "title",
            "category_code",
            "tender_method",
            "tender_announce_date",
            "bid_deadline",
            "tender_notice_status",
        ],
        [["3.79.1", "113-IT-001", "資訊系統維護案", "842", "公開招標", "2024-03-01", "2024-03-15", "found"]],
    )
    _write_csv(
        root / "core/award.csv",
        [
            "notice_no",
            "tender_id",
            "announce_date",
            "award_date",
            "award_method",
            "award_amount",
            "budget_amount",
            "bidder_count",
            "is_corrected",
            "source_url",
        ],
        [
            [
                "70000001",
                "3.79.1|113-IT-001",
                "2024-04-02",
                "2024-04-01",
                "最有利標",
                "1000000",
                "1200000",
                "2",
                "false",
                "https://example.gov.tw/70000001",
            ]
        ],
    )
    _write_csv(
        root / "core/award_flag.csv",
        ["notice_no", "flag_code", "detail"],
        [["70000001", "category_mismatch", "886"]],
    )
    _write_csv(
        root / "core/vendor.csv",
        [
            "vendor_ubn",
            "vendor_name",
            "name_type",
            "checksum_ok",
            "gcis_found",
            "gcis_company_name",
            "gcis_status",
            "capital_amount",
            "setup_date",
            "gcis_checked_at",
            "verify_result",
        ],
        [
            [
                "12345678",
                "範例資訊股份有限公司",
                "公司",
                "true",
                "true",
                "範例資訊股份有限公司",
                "核准設立",
                "50000000",
                "2010-05-01",
                "2026-12-07T00:00:00+08:00",
                "通過",
            ]
        ],
    )
    _write_csv(
        root / "core/award_vendor.csv",
        ["notice_no", "seq", "vendor_ubn", "vendor_name_raw", "vendor_ubn_raw", "name_match"],
        [["70000001", "1", "12345678", "範例資訊股份有限公司", "12345678", "一致"]],
    )
    _write_csv(
        root / "ops/ingest_run.csv",
        ["source_name", "source_file", "source_md5", "row_count"],
        [["pcc", "awards.csv", "a" * 32, "1"]],
    )
    _write_csv(
        root / "ops/load_issue_log.csv",
        ["source_name", "severity", "log_type", "ref_key", "message"],
        [["pcc", "warning", "ubn_corrected", "70000001", "打錯修正測試"]],
    )
    _write_csv(
        root / "staging/raw_award.csv",
        [
            "source_file",
            "決標公告編號",
            "機關名稱",
            "標案案號",
            "標案名稱",
            "標的分類",
            "招標方式",
            "公告日期",
            "決標金額",
            "得標廠商名稱",
            "得標廠商統編",
            "是否更正",
            "決標日期",
            "決標方式",
            "機關代碼",
            "預算金額",
            "投標廠商數",
            "原始公告網址",
            "資料備註",
        ],
        [["awards.csv", "70000001"] + [""] * 17],
    )
    _write_csv(
        root / "staging/raw_g0v_notice.csv",
        ["source_file", "unit_id", "job_number", "notice_type", "payload"],
        [["g0v.json", "3.79.1", "113-IT-001", "決標", json.dumps({"ok": True})]],
    )
    _write_csv(
        root / "staging/raw_gcis_company.csv",
        ["source_file", "ubn", "query_status", "queried_at", "payload"],
        [
            [
                "gcis.jsonl",
                "12345678",
                "ok",
                "2026-12-07T00:00:00+08:00",
                json.dumps({"Company_Name": "範例資訊股份有限公司"}, ensure_ascii=False),
            ]
        ],
    )
    _write_csv(
        root / "staging/raw_pcc_tender.csv",
        [
            "source_file",
            "分類",
            "機關名稱",
            "標案案號",
            "是否更正",
            "標案名稱",
            "傳輸次數",
            "招標方式",
            "公告日期",
            "截止投標",
            "預算金額",
            "招標公告編號",
        ],
        [["tender.csv", "842", "範例市政府資訊局", "113-IT-001", "否", "資訊系統維護案", "1", "公開招標", "2024-03-01", "2024-03-15", "1200000", "90001"]],
    )
    return root


def test_mask_db_url_hides_password() -> None:
    masked = mask_db_url("postgresql+psycopg2://tender_api:SuperSecret123@localhost:5432/tender_db")
    assert "SuperSecret123" not in masked
    assert masked == "postgresql+psycopg2://***@***:5432/tender_db"


def test_mask_db_url_hides_user_host_and_query() -> None:
    masked = mask_db_url("postgresql://tender_owner:pw@10.1.2.3:5432/tender_db?password=pw&sslmode=require")
    for secret in ("tender_owner", "10.1.2.3", "pw", "sslmode"):
        assert secret not in masked
    assert masked.endswith(":5432/tender_db")


def test_mask_db_url_without_credentials_still_hides_host() -> None:
    assert mask_db_url("postgresql://db.internal/tender_db") == "postgresql://***/tender_db"
    assert mask_db_url("not a url") == "***"


def test_valid_csv_dataset_passes_all_checks(tmp_path: Path) -> None:
    ds = _build_valid_fixture(tmp_path / "clean")
    report = run_audit(csv_dir=ds)
    assert report.ok, report.to_markdown()
    assert report.error_count == 0
    md = report.to_markdown()
    assert "PASS（全數通過）" in md
    assert "1,000,000.00" in md


def test_detects_pii_leak_and_rejected_log(tmp_path: Path) -> None:
    ds = _build_valid_fixture(tmp_path / "bad_pii")
    # 注入個資 Responsible_Name
    _write_csv(
        ds / "staging/raw_gcis_company.csv",
        ["source_file", "ubn", "query_status", "queried_at", "payload"],
        [
            [
                "gcis.jsonl",
                "12345678",
                "ok",
                "2026-12-07T00:00:00+08:00",
                json.dumps({"Company_Name": "範例", "Responsible_Name": "王小明"}, ensure_ascii=False),
            ]
        ],
    )
    # 注入 rejected / error log
    _write_csv(
        ds / "ops/load_issue_log.csv",
        ["source_name", "severity", "log_type", "ref_key", "message"],
        [["pcc", "error", "rejected", "70000099", "格式錯誤拒收"]],
    )
    report = run_audit(csv_dir=ds)
    assert not report.ok
    failed_names = {c.name for c in report.checks if not c.passed}
    assert any("個資" in n for n in failed_names)
    assert any("load_issue_log" in n for n in failed_names)


def test_detects_orphan_award_and_seed_collision(tmp_path: Path) -> None:
    ds = _build_valid_fixture(tmp_path / "bad_fk")
    # 注入孤兒 tender_id
    _write_csv(
        ds / "core/award.csv",
        [
            "notice_no",
            "tender_id",
            "announce_date",
            "award_date",
            "award_method",
            "award_amount",
            "budget_amount",
            "bidder_count",
            "is_corrected",
            "source_url",
        ],
        [["70000001", "9.99|MISSING", "2024-04-02", "2024-04-01", "最有利標", "1000000", "1200000", "2", "false", ""]],
    )
    # 注入 00000000 種子衝突
    _write_csv(
        ds / "core/vendor.csv",
        [
            "vendor_ubn",
            "vendor_name",
            "name_type",
            "checksum_ok",
            "gcis_found",
            "gcis_company_name",
            "gcis_status",
            "capital_amount",
            "setup_date",
            "gcis_checked_at",
            "verify_result",
        ],
        [
            ["00000000", "UNKNOWN", "", "", "", "", "", "", "", "", "佔位：原始統編非 8 碼或空白"],
            ["12345678", "範例資訊股份有限公司", "公司", "true", "true", "範例資訊股份有限公司", "核准設立", "50000000", "2010-05-01", "2026-12-07T00:00:00+08:00", "通過"],
        ],
    )
    report = run_audit(csv_dir=ds)
    assert not report.ok
    failed = {c.name for c in report.checks if not c.passed}
    assert any("core.award" in n for n in failed)
    assert any("core.vendor" in n for n in failed)


def test_cli_writes_markdown_report(tmp_path: Path) -> None:
    ds = _build_valid_fixture(tmp_path / "cli_ok")
    out_md = tmp_path / "out" / "report.md"
    code = main(["--csv-dir", str(ds), "--report", str(out_md)])
    assert code == 0
    assert out_md.exists()
    assert "WBS 4.6 入庫後驗證自動勾稽報告" in out_md.read_text(encoding="utf-8")

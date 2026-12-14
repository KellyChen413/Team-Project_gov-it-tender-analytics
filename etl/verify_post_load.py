"""WBS 4.6 入庫後驗證自動勾稽腳本（Issue #55，負責人：Kelly）。

用途：
1. **離線清洗檔驗證（`--csv-dir`）**：驗證清洗產出之 12 個 CSV 檔（對應 `db/schema.sql` v2.2）
   之列數、金額、PK/FK/孤兒、CHECK、個資移除、空值 15% 白名單與 `load_issue_log` 摘要。
2. **資料庫入庫後勾稽（`--db-url` 或 `.env`＋選填 `--csv-dir`）**：連線 PostgreSQL 17 核對
   各表筆數、決標／預算總金額差異（應為 0.00）、正反向孤兒、條件唯一索引、個資欄位、
   空值 15% 白名單、`core.v_vendor_award_stats` view，以及 `ops.ingest_run`／`ops.load_issue_log`
   拒絕與錯誤清單。

規範（依 docs/team-division.md 與 Issue #55）：
- 本腳本僅執行唯讀查詢與驗證，**不修改入庫程式，也不對資料庫執行寫入**。
- 驗證失敗時回傳非 0 結束碼，並輸出問題明細供開立 Issue 回報 Tim／Mars。

執行範例：
    # 1. 離線驗證清洗 CSV 資料夾
    python -m etl.verify_post_load --csv-dir data/processed/clean_csv_20261210_v2

    # 2. 連線 PostgreSQL（自動讀取 .env 之 DB_PRIMARY_URL / PRIMARY_DB_URL）並與清洗檔勾稽
    python -m etl.verify_post_load --db --csv-dir data/processed/clean_csv_20261210_v2 --report docs/qa/post-load-check.md

    # 3. 顯式指定連線字串（輸出時會自動遮罩帳密）
    python -m etl.verify_post_load --db-url postgresql://tender_api:...@localhost:5432/tender_db --csv-dir data/processed/clean_csv_20261210_v2
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

csv.field_size_limit(100 * 1024 * 1024)

# 對應 db/schema.sql v2.2 種子資料與空值白名單
SEED_CATEGORIES = {"84", "841", "842", "843", "844", "845", "849"}
SEED_FLAGS = {
    "multi_winner",
    "cat_845_repair",
    "office_machine",
    "cat_843_no_it_word",
    "category_mismatch",
    "award_before_2024",
    "amount_invalid",
    "amount_undisclosed",
    "budget_zero",
    "over_budget",
    "over_budget_5x",
    "unmapped_note",
}
VALID_NOTICE_STATUS = {"found", "pending", "not_applicable", "not_found"}
VALID_NAME_TYPES = {"公司", "分公司", "商號", "法人或機構", "可能為個人", "其他待確認"}
VALID_GCIS_STATUS = {"核准設立", "核准登記", "解散", "合併解散", "廢止", "撤銷", "停業"}
VALID_VERIFY_RESULTS = {
    "通過",
    "通過（分公司，商工登記為總公司名稱）",
    "通過，但公司狀態非核准設立",
    "商工公司登記查無（非公司型態）",
    "待人工核對（名稱不一致，可能改名）",
    "待人工核對（公司名但查無）",
    "非8碼統編，未查詢",
    "佔位：原始統編非 8 碼或空白",
}
VALID_NAME_MATCH = {"一致", "不一致", "分公司對總公司名稱"}
VALID_RUN_SOURCES = {"pcc", "pcc_tender", "g0v", "gcis"}
VALID_ISSUE_TYPES = {"rejected", "orphan_award", "placeholder_vendor", "unmapped_note", "ubn_corrected"}

# DB 設計說明 v2.2 第 5 節：允許空值超過 15% 的白名單欄位
NULL_RATE_WHITELIST: set[tuple[str, str]] = {
    ("core.award_flag", "detail"),
    ("core.tender_case", "tender_announce_date"),
    ("core.tender_case", "bid_deadline"),
}

CORE_TABLES_CSV = {
    "core.agency": "core/agency.csv",
    "core.tender_case": "core/tender_case.csv",
    "core.award": "core/award.csv",
    "core.award_flag": "core/award_flag.csv",
    "core.vendor": "core/vendor.csv",
    "core.award_vendor": "core/award_vendor.csv",
}
OPS_TABLES_CSV = {
    "ops.ingest_run": "ops/ingest_run.csv",
    "ops.load_issue_log": "ops/load_issue_log.csv",
}
STAGING_TABLES_CSV = {
    "staging.raw_award": "staging/raw_award.csv",
    "staging.raw_g0v_notice": "staging/raw_g0v_notice.csv",
    "staging.raw_gcis_company": "staging/raw_gcis_company.csv",
    "staging.raw_pcc_tender": "staging/raw_pcc_tender.csv",
}
ALL_TABLES_CSV = {**CORE_TABLES_CSV, **OPS_TABLES_CSV, **STAGING_TABLES_CSV}


@dataclass
class CheckItem:
    """單一勾稽檢核結果。"""

    category: str
    name: str
    passed: bool
    detail: str
    severity: str = "error"  # error | warning


@dataclass
class AuditReport:
    """整體驗證報告容器。"""

    generated_at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    mode: str = "csv"
    csv_dir: str | None = None
    db_target: str | None = None
    checks: list[CheckItem] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def add(self, category: str, name: str, passed: bool, detail: str, *, severity: str = "error") -> None:
        self.checks.append(CheckItem(category=category, name=name, passed=passed, detail=detail, severity=severity))

    @property
    def error_count(self) -> int:
        return sum(1 for c in self.checks if not c.passed and c.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for c in self.checks if not c.passed and c.severity == "warning")

    @property
    def ok(self) -> bool:
        return self.error_count == 0

    def to_markdown(self) -> str:
        status = "PASS（全數通過）" if self.ok else f"FAIL（{self.error_count} 項錯誤，{self.warning_count} 項警告）"
        lines = [
            "# WBS 4.6 入庫後驗證自動勾稽報告",
            "",
            f"- **執行時間**：{self.generated_at}",
            f"- **驗證模式**：`{self.mode}`",
            f"- **清洗檔來源**：`{self.csv_dir or '未指定'}`",
            f"- **資料庫目標**：`{self.db_target or '未連線（離線模式）'}`",
            f"- **整體判定**：**{status}**",
            "",
            "## 檢核明細",
            "",
            "| 構面 | 檢查項目 | 結果 | 說明 |",
            "|---|---|---|---|",
        ]
        for c in self.checks:
            badge = "PASS" if c.passed else ("WARN" if c.severity == "warning" else "FAIL")
            lines.append(f"| {c.category} | {c.name} | {badge} | {c.detail} |")

        if self.metrics:
            lines.extend(["", "## 關鍵勾稽統計", ""])
            for k, v in self.metrics.items():
                lines.append(f"- **{k}**：{v}")
        return "\n".join(lines) + "\n"


def mask_db_url(url: str | None) -> str:
    """遮罩資料庫連線字串中之帳號、密碼與主機位址，報告可直接公開存檔。

    只保留驅動、連接埠與資料庫名稱，例如
    ``postgresql+psycopg2://***@***:5432/tender_db``；查詢參數可能含密碼，一併移除。
    """
    if not url:
        return ""
    try:
        parts = urlsplit(url)
        if not parts.netloc:
            return "***"
        port = f":{parts.port}" if parts.port else ""
        cred = "***@" if (parts.username or parts.password) else ""
        netloc = f"{cred}***{port}"
        return urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    except ValueError:
        return "***"


def resolve_csv_root(csv_dir: Path) -> Path:
    """容錯處理多包一層子資料夾（如 clean_csv_20261210/clean_csv_20261210/）。"""
    if not csv_dir.exists() or not csv_dir.is_dir():
        return csv_dir
    if (csv_dir / "core").exists():
        return csv_dir
    for sub in csv_dir.iterdir():
        if sub.is_dir() and (sub / "core").exists():
            return sub
    return csv_dir


def _is_empty(val: Any) -> bool:
    return val is None or val == ""


def _read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]], bool]:
    has_bom = path.read_bytes()[:3] == b"\xef\xbb\xbf"
    with path.open("r", encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp)
        return list(reader.fieldnames or []), list(reader), has_bom


def compute_csv_baseline(csv_dir: Path, report: AuditReport) -> dict[str, Any]:
    """驗證清洗 CSV 並回傳供資料庫勾稽使用的基準統計（筆數、總金額、旗標等）。"""
    root = resolve_csv_root(csv_dir)
    report.csv_dir = str(root)

    table_counts: dict[str, int] = {}
    csv_data: dict[str, list[dict[str, str]]] = {}
    csv_headers: dict[str, list[str]] = {}
    missing_files: list[str] = []
    bom_files: list[str] = []

    for tbl, rel in ALL_TABLES_CSV.items():
        p = root / rel
        if not p.exists():
            missing_files.append(rel)
            continue
        headers, rows, has_bom = _read_csv_rows(p)
        if has_bom:
            bom_files.append(rel)
        csv_headers[tbl] = headers
        csv_data[tbl] = rows
        table_counts[tbl] = len(rows)

    report.add(
        "CSV 檔案",
        "12 檔完整性檢查",
        len(missing_files) == 0,
        "全部 12 檔齊全" if not missing_files else f"缺少檔案：{', '.join(missing_files)}",
    )
    report.add(
        "CSV 檔案",
        "UTF-8 無 BOM 檢查",
        len(bom_files) == 0,
        "全部為 UTF-8 無 BOM" if not bom_files else f"含 BOM：{', '.join(bom_files)}",
        severity="warning",
    )

    if missing_files:
        return {"table_counts": table_counts}

    # --- 1. 主鍵、外鍵與孤兒檢查 ---
    agency_codes = {r["agency_code"] for r in csv_data["core.agency"] if not _is_empty(r.get("agency_code"))}
    agency_dups = len(csv_data["core.agency"]) - len(agency_codes)
    report.add("主鍵", "core.agency 主鍵唯一", agency_dups == 0, f"{len(agency_codes):,} 筆唯一，重複 {agency_dups}")

    tender_ids: set[str] = set()
    tc_dup = tc_sep = tc_fk_ag = tc_fk_cat = tc_chk = 0
    for r in csv_data["core.tender_case"]:
        ac, cn, cat, st = r["agency_code"], r["case_no"], r["category_code"], r["tender_notice_status"]
        tid = f"{ac}|{cn}"
        if tid in tender_ids:
            tc_dup += 1
        tender_ids.add(tid)
        if "|" in ac or "|" in cn:
            tc_sep += 1
        if ac not in agency_codes:
            tc_fk_ag += 1
        if cat not in SEED_CATEGORIES:
            tc_fk_cat += 1
        ad = None if _is_empty(r["tender_announce_date"]) else date.fromisoformat(r["tender_announce_date"])
        bd = None if _is_empty(r["bid_deadline"]) else date.fromisoformat(r["bid_deadline"])
        found = st == "found"
        if (
            st not in VALID_NOTICE_STATUS
            or (found != (ad is not None and bd is not None))
            or (not found and (ad is not None or bd is not None))
            or (ad and bd and bd < ad)
        ):
            tc_chk += 1

    report.add(
        "完整性",
        "core.tender_case 主外鍵與招標日期 CHECK",
        (tc_dup + tc_sep + tc_fk_ag + tc_fk_cat + tc_chk) == 0,
        f"共 {len(tender_ids):,} 筆｜重複={tc_dup}, 分隔符={tc_sep}, 機關孤兒={tc_fk_ag}, 分類無效={tc_fk_cat}, 日期CHECK={tc_chk}",
    )

    award_nos: set[str] = set()
    award_tenders: set[str] = set()
    aw_dup = aw_fk = aw_neg_bud = 0
    award_amt_sum = Decimal("0")
    budget_amt_sum = Decimal("0")
    for r in csv_data["core.award"]:
        no, tid = r["notice_no"], r["tender_id"]
        if no in award_nos:
            aw_dup += 1
        award_nos.add(no)
        award_tenders.add(tid)
        if tid not in tender_ids:
            aw_fk += 1
        if not _is_empty(r["award_amount"]):
            award_amt_sum += Decimal(r["award_amount"])
        if not _is_empty(r["budget_amount"]):
            bud = Decimal(r["budget_amount"])
            if bud < 0:
                aw_neg_bud += 1
            budget_amt_sum += bud

    report.add(
        "完整性",
        "core.award 主外鍵與預算 CHECK",
        (aw_dup + aw_fk + aw_neg_bud) == 0,
        f"共 {len(award_nos):,} 筆｜重複={aw_dup}, 標案孤兒={aw_fk}, 負預算={aw_neg_bud}",
    )

    af_pks: set[tuple[str, str]] = set()
    af_err = 0
    for r in csv_data["core.award_flag"]:
        no, fc, det = r["notice_no"], r["flag_code"], r["detail"]
        pk = (no, fc)
        if (
            pk in af_pks
            or no not in award_nos
            or fc not in SEED_FLAGS
            or ((fc in ("category_mismatch", "unmapped_note")) != (not _is_empty(det)))
        ):
            af_err += 1
        af_pks.add(pk)
    report.add("完整性", "core.award_flag 主外鍵與 detail CHECK", af_err == 0, f"共 {len(af_pks):,} 筆｜違規={af_err}")

    vendor_ubns: set[str] = set()
    v_err = 0
    v_seed_collision = False
    for r in csv_data["core.vendor"]:
        u = r["vendor_ubn"]
        if u == "00000000":
            v_seed_collision = True
        if (
            u in vendor_ubns
            or not re.match(r"^[0-9]{8}$", u or "")
            or _is_empty(r["vendor_name"])
            or (not _is_empty(r["name_type"]) and r["name_type"] not in VALID_NAME_TYPES)
            or (not _is_empty(r["gcis_status"]) and r["gcis_status"] not in VALID_GCIS_STATUS)
            or (not _is_empty(r["verify_result"]) and r["verify_result"] not in VALID_VERIFY_RESULTS)
        ):
            v_err += 1
        vendor_ubns.add(u)
    report.add(
        "完整性",
        "core.vendor 統編格式、值域與種子衝突檢查",
        (v_err == 0 and not v_seed_collision),
        f"共 {len(vendor_ubns):,} 家｜違規={v_err}, 與種子 00000000 衝突={v_seed_collision}",
    )

    valid_ubns = vendor_ubns | {"00000000"}
    av_pks: set[tuple[str, str]] = set()
    av_uq: set[tuple[str, str]] = set()
    av_used_ubns: set[str] = set()
    av_used_awards: set[str] = set()
    av_err = 0
    placeholder_count = 0
    for r in csv_data["core.award_vendor"]:
        no, seq, u, nm = r["notice_no"], r["seq"], r["vendor_ubn"], r["name_match"]
        pk = (no, seq)
        if pk in av_pks or no not in award_nos or u not in valid_ubns or _is_empty(r["vendor_name_raw"]):
            av_err += 1
        av_pks.add(pk)
        if u == "00000000":
            placeholder_count += 1
        else:
            if (no, u) in av_uq:
                av_err += 1
            av_uq.add((no, u))
        if not _is_empty(nm) and nm not in VALID_NAME_MATCH:
            av_err += 1
        av_used_ubns.add(u)
        av_used_awards.add(no)
    report.add(
        "完整性",
        "core.award_vendor 主外鍵與條件唯一索引",
        av_err == 0,
        f"共 {len(av_pks):,} 列｜違規={av_err}, 佔位廠商(00000000)={placeholder_count}",
    )

    # 反向孤兒
    rev_tc = len(tender_ids - award_tenders)
    rev_ag = len(agency_codes - {r["agency_code"] for r in csv_data["core.tender_case"]})
    rev_v = len(vendor_ubns - av_used_ubns)
    rev_aw = len(award_nos - av_used_awards)
    report.add(
        "孤兒檢查",
        "CSV 反向孤兒檢查（無關聯子列之主檔）",
        (rev_tc + rev_ag + rev_v + rev_aw) == 0,
        f"無決標標案={rev_tc}, 無標案機關={rev_ag}, 無得標廠商={rev_v}, 無廠商決標={rev_aw}",
    )

    # --- 2. 個資與 JSON 安全性 ---
    pii_hits = 0
    bad_json = 0
    for r in csv_data["staging.raw_gcis_company"]:
        p = r.get("payload", "")
        if not _is_empty(p):
            try:
                json.loads(p)
            except ValueError:
                bad_json += 1
            if "Responsible_Name" in p or "Company_Location" in p:
                pii_hits += 1
    report.add(
        "個資安全",
        "staging.raw_gcis_company 無負責人／地址個資且 JSON 合法",
        (pii_hits == 0 and bad_json == 0),
        f"檢查 {len(csv_data['staging.raw_gcis_company']):,} 筆｜個資殘留={pii_hits}, 壞JSON={bad_json}",
    )

    # --- 3. 空值 15% 白名單規則 ---
    null_violations: list[str] = []
    for tbl in (*CORE_TABLES_CSV.keys(), *OPS_TABLES_CSV.keys()):
        rows = csv_data[tbl]
        n = len(rows)
        if n == 0:
            continue
        for col in csv_headers[tbl]:
            nulls = sum(1 for r in rows if _is_empty(r.get(col)))
            pct = nulls / n * 100
            if pct > 15.0 and (tbl, col) not in NULL_RATE_WHITELIST:
                null_violations.append(f"{tbl}.{col}={pct:.1f}%")
    report.add(
        "資料品質",
        "core/ops 空值率 15% 白名單規則",
        len(null_violations) == 0,
        "全部符合白名單" if not null_violations else f"超標非白名單：{', '.join(null_violations)}",
    )

    # --- 4. ops.load_issue_log 拒絕／錯誤清單檢視 ---
    log_sev = Counter(r.get("severity", "") for r in csv_data["ops.load_issue_log"])
    log_types = Counter(r.get("log_type", "") for r in csv_data["ops.load_issue_log"])
    error_logs = log_sev.get("error", 0)
    rejected_logs = log_types.get("rejected", 0)
    report.add(
        "匯入日誌",
        "CSV ops.load_issue_log 拒絕／錯誤清單檢查",
        (error_logs == 0 and rejected_logs == 0),
        f"共 {len(csv_data['ops.load_issue_log'])} 筆｜severity={dict(log_sev)}, log_type={dict(log_types)}",
    )

    report.metrics["CSV 決標筆數"] = f"{len(award_nos):,}"
    report.metrics["CSV 決標總金額"] = f"{award_amt_sum:,.2f}"
    report.metrics["CSV 預算總金額"] = f"{budget_amt_sum:,.2f}"
    report.metrics["CSV 廠商數（不含種子 00000000）"] = f"{len(vendor_ubns):,}"

    return {
        "table_counts": table_counts,
        "award_amount_sum": award_amt_sum,
        "budget_amount_sum": budget_amt_sum,
        "placeholder_count": placeholder_count,
    }


def verify_database(db_url: str, report: AuditReport, csv_baseline: dict[str, Any] | None = None) -> None:
    """連線 PostgreSQL 17 執行唯讀入庫後勾稽驗證。"""
    try:
        from sqlalchemy import create_engine, text
    except ImportError as exc:
        report.add("資料庫連線", "SQLAlchemy 套件檢查", False, f"缺少 sqlalchemy：{exc}")
        return

    report.db_target = mask_db_url(db_url)
    engine = create_engine(db_url, pool_pre_ping=True)

    try:
        with engine.connect() as conn:
            # 1. 各資料表筆數查詢與 CSV 勾稽
            db_counts: dict[str, int] = {}
            for tbl in (
                "core.agency",
                "core.category",
                "core.tender_case",
                "core.award",
                "core.flag_type",
                "core.award_flag",
                "core.vendor",
                "core.award_vendor",
                "ops.ingest_run",
                "ops.load_issue_log",
                "staging.raw_award",
                "staging.raw_g0v_notice",
                "staging.raw_gcis_company",
                "staging.raw_pcc_tender",
            ):
                db_counts[tbl] = int(conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one())

            report.add(
                "種子資料",
                "category (7)、flag_type (12) 與佔位廠商 00000000 存在",
                db_counts["core.category"] == 7
                and db_counts["core.flag_type"] == 12
                and int(
                    conn.execute(text("SELECT COUNT(*) FROM core.vendor WHERE vendor_ubn = '00000000'")).scalar_one()
                )
                == 1,
                f"category={db_counts['core.category']}, flag_type={db_counts['core.flag_type']}",
            )

            if csv_baseline and "table_counts" in csv_baseline:
                mismatches = []
                for tbl, csv_n in csv_baseline["table_counts"].items():
                    # core.vendor 在資料庫內會多 1 筆種子佔位廠商 00000000
                    expected_db = csv_n + 1 if tbl == "core.vendor" else csv_n
                    actual_db = db_counts.get(tbl, -1)
                    if actual_db != expected_db:
                        mismatches.append(f"{tbl}(DB={actual_db} vs 預期={expected_db})")
                report.add(
                    "筆數勾稽",
                    "DB 各表筆數與清洗 CSV 完全一致",
                    len(mismatches) == 0,
                    "全部 12 表筆數 100% 吻合（含 vendor 種子 +1）"
                    if not mismatches
                    else f"筆數不符：{', '.join(mismatches)}",
                )

            # 2. 決標與預算總金額勾稽
            row_amt = conn.execute(
                text(
                    "SELECT COALESCE(SUM(award_amount), 0), COALESCE(SUM(budget_amount), 0) "
                    "FROM core.award"
                )
            ).one()
            db_award_sum = Decimal(str(row_amt[0]))
            db_budget_sum = Decimal(str(row_amt[1]))
            report.metrics["DB 決標總金額"] = f"{db_award_sum:,.2f}"
            report.metrics["DB 預算總金額"] = f"{db_budget_sum:,.2f}"

            if csv_baseline and "award_amount_sum" in csv_baseline:
                diff_aw = db_award_sum - csv_baseline["award_amount_sum"]
                diff_bud = db_budget_sum - csv_baseline["budget_amount_sum"]
                report.add(
                    "金額勾稽",
                    "DB 與 CSV 決標／預算總金額差異為 0.00",
                    diff_aw == Decimal("0") and diff_bud == Decimal("0"),
                    f"決標金額差={diff_aw:,.2f}, 預算金額差={diff_bud:,.2f}",
                )

            # 3. 孤兒資料檢查（正向＋反向）
            orphan_queries = {
                "award→tender_case": "SELECT COUNT(*) FROM core.award a LEFT JOIN core.tender_case t ON a.tender_id = t.tender_id WHERE t.tender_id IS NULL",
                "award_vendor→award": "SELECT COUNT(*) FROM core.award_vendor av LEFT JOIN core.award a ON av.notice_no = a.notice_no WHERE a.notice_no IS NULL",
                "award_vendor→vendor": "SELECT COUNT(*) FROM core.award_vendor av LEFT JOIN core.vendor v ON av.vendor_ubn = v.vendor_ubn WHERE v.vendor_ubn IS NULL",
                "tender_case無決標": "SELECT COUNT(*) FROM core.tender_case t LEFT JOIN core.award a ON t.tender_id = a.tender_id WHERE a.notice_no IS NULL",
                "award無得標廠商": "SELECT COUNT(*) FROM core.award a LEFT JOIN core.award_vendor av ON a.notice_no = av.notice_no WHERE av.notice_no IS NULL",
                "vendor無得標紀錄(排除00000000)": "SELECT COUNT(*) FROM core.vendor v LEFT JOIN core.award_vendor av ON v.vendor_ubn = av.vendor_ubn WHERE v.vendor_ubn <> '00000000' AND av.vendor_ubn IS NULL",
            }
            orphan_results = {k: int(conn.execute(text(sql)).scalar_one()) for k, sql in orphan_queries.items()}
            total_orphans = sum(orphan_results.values())
            report.add(
                "孤兒檢查",
                "資料庫正反向孤兒檢核",
                total_orphans == 0,
                "全數為 0" if total_orphans == 0 else str({k: v for k, v in orphan_results.items() if v > 0}),
            )

            # 4. 分析 View 驗證
            view_cnt = int(conn.execute(text("SELECT COUNT(*) FROM core.v_vendor_award_stats")).scalar_one())
            view_has_placeholder = int(
                conn.execute(
                    text("SELECT COUNT(*) FROM core.v_vendor_award_stats WHERE vendor_ubn = '00000000'")
                ).scalar_one()
            )
            report.add(
                "分析檢視表",
                "core.v_vendor_award_stats 可查詢且排除佔位廠商",
                view_cnt > 0 and view_has_placeholder == 0,
                f"統計廠商數={view_cnt:,}, 含00000000筆數={view_has_placeholder}",
            )

            # 5. 個資安全檢查（staging.raw_gcis_company）
            pii_cnt = int(
                conn.execute(
                    text(
                        "SELECT COUNT(*) FROM staging.raw_gcis_company "
                        "WHERE payload IS NOT NULL AND ("
                        "jsonb_path_exists(payload, '$.**.Responsible_Name') OR "
                        "jsonb_path_exists(payload, '$.**.Company_Location'))"
                    )
                ).scalar_one()
            )
            report.add("個資安全", "DB staging.raw_gcis_company 零個資殘留", pii_cnt == 0, f"含負責人或地址筆數={pii_cnt}")

            # 6. ops.ingest_run 與 ops.load_issue_log 拒絕／錯誤清單
            bad_runs = int(
                conn.execute(text("SELECT COUNT(*) FROM ops.ingest_run WHERE status <> 'success'")).scalar_one()
            )
            report.add(
                "匯入日誌",
                "ops.ingest_run 匯入狀態皆為 success",
                bad_runs == 0 and db_counts["ops.ingest_run"] > 0,
                f"總匯入次數={db_counts['ops.ingest_run']}, 非 success 筆數={bad_runs}",
            )

            issue_rows = conn.execute(
                text(
                    "SELECT severity, log_type, COUNT(*) "
                    "FROM ops.load_issue_log GROUP BY severity, log_type ORDER BY severity, log_type"
                )
            ).all()
            issue_summary = {f"{r[0]}:{r[1]}": int(r[2]) for r in issue_rows}
            err_or_rej = sum(int(r[2]) for r in issue_rows if r[0] == "error" or r[1] == "rejected")
            report.add(
                "匯入日誌",
                "ops.load_issue_log 無 error 或 rejected 拒絕列",
                err_or_rej == 0,
                f"分布={issue_summary or '無紀錄'}",
            )
    except Exception as exc:
        report.add("資料庫連線", "PostgreSQL 驗證執行", False, f"連線或查詢失敗：{exc}")
    finally:
        engine.dispose()


def _resolve_db_url_from_env() -> str | None:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass
    active = (os.getenv("DB_ACTIVE") or os.getenv("DB_TARGET") or "primary").lower()
    if active == "backup":
        return os.getenv("DB_BACKUP_URL") or os.getenv("BACKUP_DB_URL")
    return os.getenv("DB_PRIMARY_URL") or os.getenv("PRIMARY_DB_URL")


def run_audit(
    *,
    csv_dir: Path | None = None,
    db_url: str | None = None,
) -> AuditReport:
    """程式化執行入口，供 CLI 與 pytest 呼叫。"""
    mode = "csv+db" if (csv_dir and db_url) else ("db" if db_url else "csv")
    report = AuditReport(mode=mode)

    baseline: dict[str, Any] | None = None
    if csv_dir is not None:
        baseline = compute_csv_baseline(csv_dir, report)
    if db_url is not None:
        verify_database(db_url, report, csv_baseline=baseline)

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WBS 4.6 入庫後驗證自動勾稽腳本（唯讀）")
    parser.add_argument("--csv-dir", type=Path, default=None, help="清洗後 CSV 資料夾路徑（含 core/ops/staging）")
    parser.add_argument("--db-url", type=str, default=None, help="PostgreSQL SQLAlchemy 連線字串")
    parser.add_argument("--db", action="store_true", help="自動讀取 .env 之資料庫連線設定執行 DB 勾稽")
    parser.add_argument("--report", type=Path, default=None, help="將驗證報告輸出為 Markdown 檔案")
    args = parser.parse_args(argv)

    db_url = args.db_url or (_resolve_db_url_from_env() if args.db else None)
    if not args.csv_dir and not db_url:
        parser.error("請至少提供 --csv-dir、--db-url 或 --db 其中之一。")

    report = run_audit(csv_dir=args.csv_dir, db_url=db_url)
    md = report.to_markdown()
    print(md)

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(md, encoding="utf-8")
        print(f"已寫入驗證報告：{args.report}")

    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())

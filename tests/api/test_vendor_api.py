"""WBS 5.3 GET /tender/vendor API 與資料庫設定測試套件。

以 SQLite 記憶體資料庫掛載 `core` schema（ATTACH DATABASE ':memory:' AS core），
直接執行與 PostgreSQL v2.2 相同之 SQL 與 FastAPI TestClient 端點測試，
完整驗證 docs/api_contract.md 第 1、4、5 節與 db/schema.sql v2.2 規則。
"""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.main import create_app
from src.common.config import load_settings, mask_db_url
from src.common.db import DatabaseUnavailableError, get_db

REPO_ROOT = Path(__file__).resolve().parents[2]
MOCK_DIR = REPO_ROOT / "docs" / "api" / "mock"


def _create_in_memory_core_session_factory() -> sessionmaker[Session]:
    """建立對齊 db/schema.sql v2.2 core schema 的 SQLite 測試資料庫。"""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _attach_core_schema(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("ATTACH DATABASE ':memory:' AS core")
        cursor.close()

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE core.agency (
                    agency_code TEXT PRIMARY KEY,
                    agency_name TEXT NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE core.category (
                    category_code TEXT PRIMARY KEY,
                    category_name TEXT NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE core.tender_case (
                    tender_id TEXT PRIMARY KEY,
                    agency_code TEXT NOT NULL,
                    case_no TEXT NOT NULL,
                    title TEXT NOT NULL,
                    category_code TEXT NOT NULL,
                    tender_method TEXT,
                    tender_announce_date DATE,
                    bid_deadline DATE,
                    tender_notice_status TEXT NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE core.award (
                    notice_no TEXT PRIMARY KEY,
                    tender_id TEXT NOT NULL,
                    announce_date DATE NOT NULL,
                    award_date DATE,
                    award_method TEXT,
                    award_amount NUMERIC(18, 2),
                    budget_amount NUMERIC(18, 2),
                    bidder_count INTEGER,
                    is_corrected BOOLEAN NOT NULL DEFAULT 0,
                    source_url TEXT
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE core.vendor (
                    vendor_ubn TEXT PRIMARY KEY,
                    vendor_name TEXT NOT NULL,
                    name_type TEXT,
                    checksum_ok BOOLEAN,
                    gcis_found BOOLEAN,
                    gcis_company_name TEXT,
                    gcis_status TEXT,
                    capital_amount NUMERIC(18, 0),
                    setup_date DATE,
                    gcis_checked_at TEXT,
                    verify_result TEXT
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE core.award_vendor (
                    notice_no TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    vendor_ubn TEXT NOT NULL,
                    vendor_name_raw TEXT NOT NULL,
                    vendor_ubn_raw TEXT,
                    name_match TEXT,
                    PRIMARY KEY (notice_no, seq)
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE core.award_flag (
                    notice_no TEXT NOT NULL,
                    flag_code TEXT NOT NULL,
                    detail TEXT,
                    PRIMARY KEY (notice_no, flag_code)
                )
                """
            )
        )

        # 機關與分類種子
        conn.execute(
            text(
                """
                INSERT INTO core.agency (agency_code, agency_name) VALUES
                    ('3.79.1', '範例市政府資訊局'),
                    ('3.15.86', '範例部數位發展司'),
                    ('A.10', '範例部資訊處'),
                    ('A.20', '範例縣政府計畫處'),
                    ('A.30', '範例科技中心')
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO core.category (category_code, category_name) VALUES
                    ('842', '軟體執行服務'),
                    ('843', '資料處理服務'),
                    ('849', '其他電腦服務')
                """
            )
        )

        # 廠商：含佔位廠商 00000000、前導 0 統編、一般公司、非公司型態（NULL 狀態／資本額）
        conn.execute(
            text(
                """
                INSERT INTO core.vendor
                    (vendor_ubn, vendor_name, gcis_status, capital_amount)
                VALUES
                    ('00000000', 'UNKNOWN', NULL, NULL),
                    ('23456789', '示範系統整合有限公司', '核准設立', 120000000),
                    ('12345678', '範例資訊股份有限公司', '核准設立', 50000000),
                    ('04383129', '財團法人範例資訊研究院', NULL, NULL),
                    ('99887766', '無得標紀錄測試股份有限公司', '核准設立', 10000000)
                """
            )
        )

        # 標案
        conn.execute(
            text(
                """
                INSERT INTO core.tender_case
                    (tender_id, agency_code, case_no, title, category_code, tender_notice_status)
                VALUES
                    ('3.15.86|113-01', '3.15.86', '113-01', '核心雲端平台建置案', '842', 'found'),
                    ('3.79.1|113-02', '3.79.1', '113-02', '113年度資訊系統維護案', '843', 'found'),
                    ('A.10|114-03', 'A.10', '114-03', '資料倉儲擴充案', '842', 'found'),
                    ('A.20|114-04', 'A.20', '114-04', '網路安全監控維運案', '849', 'found'),
                    ('A.30|115-05', 'A.30', '115-05', 'AI 客服試辦案', '842', 'found'),
                    ('3.79.1|114-06', '3.79.1', '114-06', '系統研究委託案（前導0統編）', '843', 'found'),
                    ('3.15.86|114-07', '3.15.86', '114-07', '共同投標大型系統整合案', '842', 'found'),
                    ('3.15.86|114-08', '3.15.86', '114-08', '未知統編超高額標案', '842', 'found'),
                    ('3.79.1|115-09', '3.79.1', '115-09', '契約變更減價與零預算案', '843', 'not_applicable')
                """
            )
        )

        # 決標公告
        conn.execute(
            text(
                """
                INSERT INTO core.award
                    (notice_no, tender_id, announce_date, award_date, award_amount, budget_amount)
                VALUES
                    -- 23456789 橫跨 4 個機關（測試 top_agencies 僅取前 3 名）
                    ('N001', '3.15.86|113-01', '2024-03-15', '2024-03-10', 40000000, 42000000),
                    ('N002', '3.79.1|113-02',  '2024-05-20', '2024-05-15', 30000000, 32000000),
                    ('N003', 'A.10|114-03',    '2025-02-10', '2025-02-05', 20000000, 25000000),
                    ('N004', 'A.20|114-04',    '2025-06-18', '2025-06-12', 10000000, 10000000),
                    -- 12345678：2025 單獨得標 1 筆 + 2026 負數減價／預算 0（不應污染決標率）
                    ('N005', 'A.30|115-05',    '2025-08-01', '2025-07-28', 15000000, 16000000),
                    ('N009', '3.79.1|115-09',  '2026-01-10', NULL,         -287000,  0),
                    -- 04383129（前導 0、非公司型態）：預算為 NULL（avg_award_rate 應為 null）
                    ('N006', '3.79.1|114-06',  '2025-04-01', '2025-03-28', 8000000,  NULL),
                    -- 共同得標（23456789 + 12345678 共享 9,000 萬：不計入排名總額與件數）
                    ('N007', '3.15.86|114-07', '2025-09-01', '2025-08-29', 90000000, 95000000),
                    -- 佔位廠商 00000000（即使金額最大也不得進排行）
                    ('N008', '3.15.86|114-08', '2025-10-01', '2025-09-25', 999000000, 999000000)
                """
            )
        )

        # 得標廠商關聯
        conn.execute(
            text(
                """
                INSERT INTO core.award_vendor
                    (notice_no, seq, vendor_ubn, vendor_name_raw, vendor_ubn_raw)
                VALUES
                    ('N001', 1, '23456789', '示範系統整合有限公司', '23456789'),
                    ('N002', 1, '23456789', '示範系統整合有限公司', '23456789'),
                    ('N003', 1, '23456789', '示範系統整合有限公司', '23456789'),
                    ('N004', 1, '23456789', '示範系統整合有限公司', '23456789'),
                    ('N005', 1, '12345678', '範例資訊股份有限公司', '12345678'),
                    ('N009', 1, '12345678', '範例資訊股份有限公司', '12345678'),
                    ('N006', 1, '04383129', '財團法人範例資訊研究院', '04383129'),
                    ('N007', 1, '23456789', '示範系統整合有限公司', '23456789'),
                    ('N007', 2, '12345678', '範例資訊股份有限公司', '12345678'),
                    ('N008', 1, '00000000', '某未提供統編單位', '')
                """
            )
        )

    return sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    session_factory = _create_in_memory_core_session_factory()
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client


# =====================================================================
# 1. 排行模式（GET /tender/vendor）
# =====================================================================


def test_ranking_excludes_placeholder_and_joint_awards(client: TestClient) -> None:
    resp = client.get("/tender/vendor", params={"year_from": 2024, "year_to": 2026})
    assert resp.status_code == 200
    data = resp.json()

    tax_ids = [item["tax_id"] for item in data]
    # 佔位廠商 00000000 即使金額 9.99 億也絕不進排行
    assert "00000000" not in tax_ids
    # 僅有單獨得標紀錄之廠商依金額降冪排序
    assert tax_ids == ["23456789", "12345678", "04383129"]

    # 23456789：4 筆單獨得標共 1 億（不含 N007 共同得標 9,000 萬）
    top1 = data[0]
    assert top1["award_count"] == 4
    assert top1["award_total"] == 100000000
    assert top1["company_status"] == "核准設立"
    assert top1["capital_amount"] == 120000000
    # 平均決標率 = avg(40/42, 30/32, 20/25, 10/10) = avg(0.95238, 0.9375, 0.8, 1.0) = 0.922
    assert top1["avg_award_rate"] == pytest.approx(0.922, abs=0.001)
    # top_agencies 最多 3 筆，依金額降冪（排除第 4 名 1,000 萬的範例縣政府計畫處）
    assert len(top1["top_agencies"]) == 3
    assert [a["agency_name"] for a in top1["top_agencies"]] == [
        "範例部數位發展司",
        "範例市政府資訊局",
        "範例部資訊處",
    ]
    assert top1["top_agencies"][0] == {
        "agency_name": "範例部數位發展司",
        "award_count": 1,
        "award_total": 40000000,
    }

    # 12345678：N005 (1500萬/1600萬=0.9375) + N009 (-287000，預算0排除算決標率)
    top2 = data[1]
    assert top2["award_count"] == 2
    assert top2["award_total"] == 14713000
    assert top2["avg_award_rate"] == 0.938

    # 04383129：前導 0 保留、非公司型態空值不省略欄位
    top3 = data[2]
    assert top3["tax_id"] == "04383129"
    assert "company_status" in top3 and top3["company_status"] is None
    assert "capital_amount" in top3 and top3["capital_amount"] is None
    assert "avg_award_rate" in top3 and top3["avg_award_rate"] is None


def test_ranking_respects_top_and_filters(client: TestClient) -> None:
    # top=1 限制筆數
    resp_top1 = client.get("/tender/vendor", params={"top": 1, "year_from": 2024, "year_to": 2026})
    assert resp_top1.status_code == 200
    assert len(resp_top1.json()) == 1
    assert resp_top1.json()[0]["tax_id"] == "23456789"

    # 年度篩選：僅 2024 年（只有 23456789 有 2 筆，共 7,000 萬）
    resp_2024 = client.get("/tender/vendor", params={"year_from": 2024, "year_to": 2024})
    assert resp_2024.status_code == 200
    assert len(resp_2024.json()) == 1
    assert resp_2024.json()[0]["award_count"] == 2
    assert resp_2024.json()[0]["award_total"] == 70000000

    # 機關篩選：3.79.1（範例市政府資訊局）
    resp_ag = client.get(
        "/tender/vendor",
        params={"year_from": 2024, "year_to": 2026, "agency": "3.79.1"},
    )
    assert resp_ag.status_code == 200
    assert [r["tax_id"] for r in resp_ag.json()] == ["23456789", "04383129", "12345678"]

    # 分類篩選（供 Dashboard 連動）：843 資料處理服務
    resp_cat = client.get(
        "/tender/vendor",
        params={"year_from": 2024, "year_to": 2026, "category": "843"},
    )
    assert resp_cat.status_code == 200
    assert [r["tax_id"] for r in resp_cat.json()] == ["23456789", "04383129", "12345678"]


# =====================================================================
# 2. 比較模式（GET /tender/vendor?tax_ids=...）
# =====================================================================


def test_compare_preserves_parameter_order_and_handles_zero_awards(client: TestClient) -> None:
    resp = client.get(
        "/tender/vendor",
        params={
            "tax_ids": "04383129,99887766,23456789,04383129",
            "year_from": 2024,
            "year_to": 2026,
        },
    )
    assert resp.status_code == 200
    data = resp.json()

    # 順序完全依照參數（去重後保留首次出現順序），不依金額重排
    assert [item["tax_id"] for item in data] == ["04383129", "99887766", "23456789"]

    # 存在但無得標紀錄之廠商仍回傳完整結構
    zero_vendor = data[1]
    assert zero_vendor["award_count"] == 0
    assert zero_vendor["award_total"] == 0
    assert zero_vendor["avg_award_rate"] is None
    assert zero_vendor["top_agencies"] == []


def test_compare_unknown_tax_ids_returns_empty_list(client: TestClient) -> None:
    resp = client.get("/tender/vendor", params={"tax_ids": "77777777,88888888"})
    assert resp.status_code == 200
    assert resp.json() == []


# =====================================================================
# 3. 明細模式（GET /tender/vendor?tax_id=...）
# =====================================================================


def test_detail_returns_object_with_awards_including_joint_and_null_date(client: TestClient) -> None:
    resp = client.get(
        "/tender/vendor",
        params={"tax_id": "12345678", "year_from": 2024, "year_to": 2026},
    )
    assert resp.status_code == 200
    detail = resp.json()
    assert isinstance(detail, dict)
    assert detail["tax_id"] == "12345678"
    assert detail["name"] == "範例資訊股份有限公司"
    # 統計維持單獨得標（2 筆），不重複加計 N007 共同得標
    assert detail["award_count"] == 2
    assert detail["award_total"] == 14713000

    # awards 明細包含所有參與得標案（含 N007 共同得標與 N009 NULL 決標日）
    awards = detail["awards"]
    assert len(awards) == 3
    # 排序：有決標日者依決標日降冪，NULL 決標日排在最後
    assert [a["case_no"] for a in awards] == ["114-07", "115-05", "115-09"]
    assert awards[0]["award_date"] == "2025-08-29"
    assert awards[2]["award_date"] is None
    assert awards[2]["award_amount"] == -287000
    # 共同得標標示：N007 為 2 家共同得標，其餘單獨得標
    assert awards[0]["is_joint"] is True
    assert awards[0]["n_winners"] == 2
    assert all(a["is_joint"] is False and a["n_winners"] == 1 for a in awards[1:])


def test_detail_not_found_and_placeholder_return_404(client: TestClient) -> None:
    resp_missing = client.get("/tender/vendor", params={"tax_id": "77777777"})
    assert resp_missing.status_code == 404
    assert "detail" in resp_missing.json()

    resp_placeholder = client.get("/tender/vendor", params={"tax_id": "00000000"})
    assert resp_placeholder.status_code == 404


# =====================================================================
# 4. 參數驗證、錯誤碼、健康檢查與契約欄位對齊
# =====================================================================


@pytest.mark.parametrize(
    "params,expected_status",
    [
        ({"tax_id": "12345678", "tax_ids": "23456789"}, 400),
        ({"year_from": 2026, "year_to": 2024}, 400),
        ({"tax_ids": "11111111,22222222,33333333,44444444,55555555,66666666"}, 400),
        ({"tax_ids": " , , "}, 400),
        ({"tax_id": "1234"}, 400),
        ({"tax_ids": "12345678,ABCDEFGH"}, 400),
        ({"top": 0}, 422),
        ({"top": 101}, 422),
        ({"year_from": "not-an-int"}, 422),
    ],
)
def test_validation_error_status_codes(
    client: TestClient,
    params: dict[str, object],
    expected_status: int,
) -> None:
    resp = client.get("/tender/vendor", params=params)
    assert resp.status_code == expected_status
    assert "detail" in resp.json()


def test_contract_schema_matches_mock_json_keys(client: TestClient) -> None:
    """確保回傳欄位鍵名與 docs/api/mock/vendor_top.json 及 vendor_detail.json 100% 一致。"""
    mock_top = json.loads((MOCK_DIR / "vendor_top.json").read_text(encoding="utf-8"))
    mock_detail = json.loads((MOCK_DIR / "vendor_detail.json").read_text(encoding="utf-8"))

    top_resp = client.get("/tender/vendor", params={"year_from": 2024, "year_to": 2026}).json()
    assert set(top_resp[0].keys()) == set(mock_top[0].keys())
    assert set(top_resp[0]["top_agencies"][0].keys()) == set(mock_top[0]["top_agencies"][0].keys())

    detail_resp = client.get(
        "/tender/vendor",
        params={"tax_id": "12345678", "year_from": 2024, "year_to": 2026},
    ).json()
    assert set(detail_resp.keys()) == set(mock_detail.keys())
    assert set(detail_resp["awards"][0].keys()) == set(mock_detail["awards"][0].keys())


def test_health_and_openapi_routes(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["database"] in ("primary", "backup")

    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert "/tender/vendor" in paths
    assert "/health" in paths


def test_db_unavailable_returns_503() -> None:
    app = create_app()

    def _broken_db() -> Generator[Session, None, None]:
        raise DatabaseUnavailableError("主庫與備援庫皆無法連線")
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = _broken_db
    with TestClient(app) as broken_client:
        resp_vendor = broken_client.get("/tender/vendor")
        assert resp_vendor.status_code == 503
        assert "detail" in resp_vendor.json()

        resp_health = broken_client.get("/health")
        assert resp_health.status_code == 503


def test_operational_error_during_query_returns_503() -> None:
    app = create_app()

    class _FailingSession:
        def execute(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    def _failing_db():
        yield _FailingSession()

    app.dependency_overrides[get_db] = _failing_db
    with TestClient(app) as failing_client:
        resp = failing_client.get("/tender/vendor")
        assert resp.status_code == 503


def test_config_supports_new_and_legacy_env_vars_and_masks_passwords() -> None:
    cfg_new = load_settings(
        {
            "DB_TARGET": "backup",
            "PRIMARY_DB_URL": "postgresql://u:secret1@127.0.0.1:5432/tender_db",
            "BACKUP_DB_URL": "postgresql://u:secret2@127.0.0.1:6543/tender_db",
        }
    )
    assert cfg_new.db_target == "backup"
    assert "6543" in cfg_new.active_db_url

    cfg_legacy = load_settings(
        {
            "DB_ACTIVE": "primary",
            "DB_PRIMARY_URL": "postgresql://u:legacy_pw@localhost:5432/tender",
        }
    )
    assert cfg_legacy.db_target == "primary"
    assert "5432" in cfg_legacy.active_db_url

    masked = mask_db_url("postgresql+psycopg://tender_api:super_secret@127.0.0.1:5432/tender_db")
    assert "super_secret" not in masked
    assert "tender_api:***@" in masked


def test_top_agencies_groups_by_agency_code_not_name() -> None:
    """不同機關代碼但同名的機關不可被合併計算。"""
    from src.api.repositories.vendor_repository import VendorFilter, VendorRepository

    factory = _create_in_memory_core_session_factory()
    with factory() as session:
        session.execute(
            text(
                "INSERT INTO core.agency (agency_code, agency_name) VALUES "
                "('B.1', '同名機關'), ('B.2', '同名機關')"
            )
        )
        session.execute(
            text(
                "INSERT INTO core.tender_case "
                "(tender_id, agency_code, case_no, title, category_code, tender_notice_status) VALUES "
                "('B.1|X1', 'B.1', 'X1', '同名甲案', '842', 'found'), "
                "('B.2|X2', 'B.2', 'X2', '同名乙案', '842', 'found')"
            )
        )
        session.execute(
            text(
                "INSERT INTO core.award "
                "(notice_no, tender_id, announce_date, award_date, award_amount, budget_amount) VALUES "
                "('M1', 'B.1|X1', '2025-01-10', '2025-01-05', 1000, 1000), "
                "('M2', 'B.2|X2', '2025-01-11', '2025-01-06', 2000, 2000)"
            )
        )
        session.execute(
            text(
                "INSERT INTO core.award_vendor (notice_no, seq, vendor_ubn, vendor_name_raw) VALUES "
                "('M1', 1, '99887766', '無得標紀錄測試股份有限公司'), "
                "('M2', 1, '99887766', '無得標紀錄測試股份有限公司')"
            )
        )
        session.commit()

        repo = VendorRepository(session)
        result = repo.fetch_top_agencies_for_vendors(
            ["99887766"], VendorFilter(year_from=2024, year_to=2026)
        )

    agencies = result["99887766"]
    assert len(agencies) == 2
    assert [a["award_total"] for a in agencies] == [2000, 1000]
    assert all(a["agency_name"] == "同名機關" and a["award_count"] == 1 for a in agencies)


def test_avg_award_rate_excludes_over_budget_5x_flag() -> None:
    """帶 over_budget_5x 旗標的決標不計入 avg_award_rate，但保留件數與得標總額。"""
    from src.api.repositories.vendor_repository import VendorFilter, VendorRepository

    factory = _create_in_memory_core_session_factory()
    with factory() as session:
        session.execute(
            text(
                "INSERT INTO core.tender_case "
                "(tender_id, agency_code, case_no, title, category_code, tender_notice_status) VALUES "
                "('3.79.1|OB1', '3.79.1', 'OB1', '正常案', '842', 'found'), "
                "('3.79.1|OB2', '3.79.1', 'OB2', '十倍異常案', '842', 'found')"
            )
        )
        session.execute(
            text(
                "INSERT INTO core.award "
                "(notice_no, tender_id, announce_date, award_date, award_amount, budget_amount) VALUES "
                "('OB_N1', '3.79.1|OB1', '2026-01-10', '2026-01-05', 900, 1000), "
                "('OB_N2', '3.79.1|OB2', '2026-02-06', '2026-02-05', 10000, 1000)"
            )
        )
        session.execute(
            text(
                "INSERT INTO core.award_vendor (notice_no, seq, vendor_ubn, vendor_name_raw) VALUES "
                "('OB_N1', 1, '99887766', '無得標紀錄測試股份有限公司'), "
                "('OB_N2', 1, '99887766', '無得標紀錄測試股份有限公司')"
            )
        )
        session.execute(
            text(
                "INSERT INTO core.award_flag (notice_no, flag_code) VALUES ('OB_N2', 'over_budget_5x')"
            )
        )
        session.commit()

        repo = VendorRepository(session)
        filters = VendorFilter(year_from=2024, year_to=2026)
        top_rows = repo.fetch_top_vendors(filters, top=20)
        by_id_rows = repo.fetch_vendors_by_tax_ids(["99887766"], filters)

    top_row = next(r for r in top_rows if r["tax_id"] == "99887766")
    by_id_row = by_id_rows[0]
    for row in (top_row, by_id_row):
        assert row["award_count"] == 2
        assert float(row["award_total"]) == 10900.0
        assert round(float(row["avg_award_rate"]), 3) == 0.900

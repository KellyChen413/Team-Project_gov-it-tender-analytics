"""WBS 5.1 GET /tender/search 測試。

沿用 test_vendor_api 的 SQLite 記憶體資料庫（core schema v2.2），
另外補一個分批決標的標案（同一 tender_id 兩則決標公告）。
"""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from src.api.main import create_app
from src.api.services.search_service import compute_award_rate
from src.common.db import get_db
from tests.api.test_vendor_api import _create_in_memory_core_session_factory

# 共用的全年度區間（假資料在 2024–2026）
ALL_YEARS = {"year_from": 2024, "year_to": 2026}


def _add_split_award(session_factory) -> None:
    """加一個分批決標的標案：兩批各自有金額、預算與得標廠商。"""
    with session_factory() as db:
        db.execute(
            text(
                """
                INSERT INTO core.tender_case
                    (tender_id, agency_code, case_no, title, category_code, tender_notice_status)
                VALUES ('A.10|115-10', 'A.10', '115-10', '分批決標_測試案 100%', '849', 'found')
                """
            )
        )
        db.execute(
            text(
                """
                INSERT INTO core.award
                    (notice_no, tender_id, announce_date, award_date, award_amount, budget_amount)
                VALUES
                    ('N010', 'A.10|115-10', '2026-03-01', '2026-02-20', 3000000, 4000000),
                    ('N011', 'A.10|115-10', '2026-04-01', '2026-03-25', 5000000, 6000000)
                """
            )
        )
        db.execute(
            text(
                """
                INSERT INTO core.award_vendor
                    (notice_no, seq, vendor_ubn, vendor_name_raw, vendor_ubn_raw)
                VALUES
                    ('N010', 1, '12345678', '範例資訊股份有限公司', '12345678'),
                    ('N011', 1, '12345678', '範例資訊股份有限公司', '12345678'),
                    ('N011', 2, '23456789', '示範系統整合有限公司', '23456789')
                """
            )
        )
        db.commit()


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    session_factory = _create_in_memory_core_session_factory()
    _add_split_award(session_factory)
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


def _search(client: TestClient, **params) -> dict:
    query = dict(ALL_YEARS)
    query.update(params)
    resp = client.get("/tender/search", params=query)
    assert resp.status_code == 200, resp.text
    return resp.json()


# =====================================================================
# 1. 基本回應格式
# =====================================================================


def test_default_response_shape_and_sort(client: TestClient) -> None:
    data = _search(client)
    # 9 個原有標案 + 1 個分批決標標案
    assert data["total"] == 10
    assert data["page"] == 1
    assert data["page_size"] == 20
    assert len(data["items"]) == 10

    # 預設依公告日期新到舊
    dates = [item["announce_date"] for item in data["items"]]
    assert dates == sorted(dates, reverse=True)

    # 契約欄位都要在，沒有值時是 null 而不是省略
    expected_keys = {
        "tender_id", "agency_code", "agency_name", "case_no", "title", "category",
        "category_name", "budget_amount", "announce_date", "status", "award_date",
        "award_amount", "award_rate", "vendors",
    }
    for item in data["items"]:
        assert set(item) == expected_keys
        assert item["status"] == "awarded"


def test_single_item_values(client: TestClient) -> None:
    data = _search(client, keyword="核心雲端")
    assert data["total"] == 1
    item = data["items"][0]
    assert item == {
        "tender_id": "3.15.86|113-01",
        "agency_code": "3.15.86",
        "agency_name": "範例部數位發展司",
        "case_no": "113-01",
        "title": "核心雲端平台建置案",
        "category": "842",
        "category_name": "軟體執行服務",
        "budget_amount": 42000000,
        "announce_date": "2024-03-15",
        "status": "awarded",
        "award_date": "2024-03-10",
        "award_amount": 40000000,
        "award_rate": 0.952,
        "vendors": [{"tax_id": "23456789", "name": "示範系統整合有限公司"}],
    }


# =====================================================================
# 2. 廠商與特殊資料
# =====================================================================


def test_joint_award_lists_all_vendors(client: TestClient) -> None:
    item = _search(client, keyword="共同投標")["items"][0]
    assert [v["tax_id"] for v in item["vendors"]] == ["23456789", "12345678"]


def test_placeholder_vendor_follows_contract_unknown(client: TestClient) -> None:
    item = _search(client, keyword="未知統編")["items"][0]
    assert item["vendors"] == [{"tax_id": "00000000", "name": "UNKNOWN"}]


def test_split_award_is_merged_into_one_item(client: TestClient) -> None:
    data = _search(client, keyword="分批決標")
    assert data["total"] == 1
    item = data["items"][0]
    # 金額與預算為兩批加總，公告日取最早、決標日取最晚
    assert item["award_amount"] == 8000000
    assert item["budget_amount"] == 10000000
    assert item["award_rate"] == 0.8
    assert item["announce_date"] == "2026-03-01"
    assert item["award_date"] == "2026-03-25"
    # 同一廠商在兩批都有，只列一次
    assert [v["tax_id"] for v in item["vendors"]] == ["12345678", "23456789"]


def test_null_and_zero_budget_give_null_rate(client: TestClient) -> None:
    no_budget = _search(client, keyword="前導0")["items"][0]
    assert no_budget["budget_amount"] is None
    assert no_budget["award_rate"] is None

    zero_budget = _search(client, keyword="零預算")["items"][0]
    assert zero_budget["budget_amount"] == 0
    assert zero_budget["award_rate"] is None
    assert zero_budget["award_date"] is None


def test_compute_award_rate() -> None:
    assert compute_award_rate(4350000, 4800000) == 0.906
    assert compute_award_rate(None, 100) is None
    assert compute_award_rate(100, None) is None
    assert compute_award_rate(100, 0) is None


# =====================================================================
# 3. 篩選
# =====================================================================


def test_keyword_is_case_insensitive(client: TestClient) -> None:
    upper = _search(client, keyword="AI")
    lower = _search(client, keyword="ai")
    assert upper["total"] == 1
    assert lower["total"] == 1


def test_keyword_wildcards_are_literal(client: TestClient) -> None:
    # % 與 _ 當一般文字比對，不可變成萬用字元
    assert _search(client, keyword="%")["total"] == 1
    assert _search(client, keyword="_")["total"] == 1
    assert _search(client, keyword="100%")["items"][0]["tender_id"] == "A.10|115-10"


def test_agency_category_year_and_budget_filters(client: TestClient) -> None:
    agency = _search(client, agency="3.79.1")
    assert {i["tender_id"] for i in agency["items"]} == {
        "3.79.1|113-02", "3.79.1|114-06", "3.79.1|115-09",
    }

    category = _search(client, category="849")
    assert {i["tender_id"] for i in category["items"]} == {"A.20|114-04", "A.10|115-10"}

    year_2024 = client.get("/tender/search", params={"year_from": 2024, "year_to": 2024}).json()
    assert year_2024["total"] == 2

    budget = _search(client, budget_min=30000000, budget_max=95000000)
    assert {i["tender_id"] for i in budget["items"]} == {
        "3.15.86|113-01", "3.79.1|113-02", "3.15.86|114-07",
    }


def test_blank_text_filters_are_ignored(client: TestClient) -> None:
    assert _search(client, keyword="  ", agency="")["total"] == 10


def test_status_filter(client: TestClient) -> None:
    assert _search(client, status="awarded")["total"] == 10
    # 目前只有決標資料：open／failed 回空結果（契約待決事項 6）
    assert _search(client, status="open") == {"items": [], "total": 0, "page": 1, "page_size": 20}
    assert _search(client, status="failed")["total"] == 0


# =====================================================================
# 4. 排序與分頁
# =====================================================================


def test_sort_by_award_amount_asc(client: TestClient) -> None:
    items = _search(client, sort="award_amount", order="asc")["items"]
    amounts = [i["award_amount"] for i in items]
    assert amounts == sorted(amounts)
    assert amounts[0] == -287000


def test_sort_by_budget_puts_null_last(client: TestClient) -> None:
    for order in ("asc", "desc"):
        items = _search(client, sort="budget_amount", order=order)["items"]
        assert items[-1]["budget_amount"] is None


def test_pagination(client: TestClient) -> None:
    page1 = _search(client, page=1, page_size=4)
    page2 = _search(client, page=2, page_size=4)
    page3 = _search(client, page=3, page_size=4)
    assert page1["total"] == 10
    assert [len(p["items"]) for p in (page1, page2, page3)] == [4, 4, 2]

    # 三頁合起來不重複、不遺漏
    ids = [i["tender_id"] for p in (page1, page2, page3) for i in p["items"]]
    assert len(ids) == len(set(ids)) == 10

    # 超過最後一頁：回空陣列，total 照實回傳
    beyond = _search(client, page=9, page_size=4)
    assert beyond["items"] == []
    assert beyond["total"] == 10


# =====================================================================
# 5. 錯誤處理
# =====================================================================


@pytest.mark.parametrize(
    "params",
    [
        {"year_from": 2026, "year_to": 2024},
    ],
)
def test_bad_combinations_return_400(client: TestClient, params: dict) -> None:
    resp = client.get("/tender/search", params=params)
    assert resp.status_code == 400
    assert "detail" in resp.json()


def test_inverted_budget_range_returns_empty_not_400(client: TestClient) -> None:
    # 契約第 1 節的 400 只列 year_from > year_to；預算區間顛倒視為查無資料
    resp = client.get("/tender/search", params={"budget_min": 100, "budget_max": 10})
    assert resp.status_code == 200
    assert resp.json()["items"] == []
    assert resp.json()["total"] == 0


@pytest.mark.parametrize(
    "params",
    [
        {"page_size": 101},
        {"page": 0},
        {"sort": "title"},
        {"order": "up"},
        {"status": "closed"},
        {"budget_min": "abc"},
        {"year_from": "abc"},
    ],
)
def test_invalid_params_return_422(client: TestClient, params: dict) -> None:
    assert client.get("/tender/search", params=params).status_code == 422


def test_database_down_returns_503() -> None:
    app = create_app()

    class _BrokenSession:
        def execute(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

        def close(self) -> None:
            return None

    def _broken_db() -> Generator[_BrokenSession, None, None]:
        yield _BrokenSession()

    app.dependency_overrides[get_db] = _broken_db
    with TestClient(app) as test_client:
        resp = test_client.get("/tender/search")
    assert resp.status_code == 503


def test_search_route_is_registered_in_openapi(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert "/tender/search" in paths


def test_award_rate_null_for_negative_award_or_non_positive_budget() -> None:
    from src.api.services.search_service import compute_award_rate

    # 負值決標（減價／更正）不算決標率
    assert compute_award_rate(-287000, 1000000) is None
    # 預算為負或 0 也不算
    assert compute_award_rate(500000, -1) is None
    assert compute_award_rate(500000, 0) is None
    # 正常情況
    assert compute_award_rate(952000, 1000000) == 0.952

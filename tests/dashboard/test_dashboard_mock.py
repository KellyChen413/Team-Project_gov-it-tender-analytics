"""Dashboard（WBS 5.4.1 & 5.4.4）Mock 資料層、7 張圖表與 Streamlit AppTest 驗證。"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import plotly.graph_objects as go
import pytest
from streamlit.testing.v1 import AppTest

from dashboard.app import _weighted_award_rate
from dashboard.api_client import APIError, FilterParams, TenderAPIClient
from dashboard.charts import format_ntd, format_pct
from dashboard.charts_search import (
    build_category_share_chart,
    build_search_results_table,
    build_top_agencies_chart,
)
from dashboard.charts_trend import (
    build_award_rate_trend_chart,
    build_monthly_trend_chart,
)
from dashboard.charts_vendor import (
    build_top_vendors_chart,
    build_vendor_awards_table,
    build_vendor_compare_chart,
    build_vendor_compare_table,
)


@pytest.fixture()
def mock_client() -> TenderAPIClient:
    return TenderAPIClient(mode="mock")


def test_health_and_agency_options(mock_client: TenderAPIClient) -> None:
    assert mock_client.get_health() == {"status": "ok", "database": "mock"}
    agencies = mock_client.get_agency_options()
    codes = {code for code, _ in agencies}
    assert {"3.79.1", "A.15.2", "3.82.4"}.issubset(codes)


def test_search_mock_and_filters(mock_client: TenderAPIClient) -> None:
    res_all = mock_client.search_tenders(FilterParams())
    assert res_all["total"] == 3
    assert len(res_all["items"]) == 3

    res_kw = mock_client.search_tenders(FilterParams(keyword="雲端資安"))
    assert res_kw["total"] == 1
    assert res_kw["items"][0]["tender_id"] == "A.15.2|1140088"

    res_cat = mock_client.search_tenders(FilterParams(category="843"))
    assert res_cat["total"] == 2

    res_year = mock_client.search_tenders(FilterParams(year_from=2024, year_to=2024))
    assert res_year["total"] == 1
    assert res_year["items"][0]["announce_date"].startswith("2024")


def test_trend_mock_granularities_and_groups(mock_client: TenderAPIClient) -> None:
    months = mock_client.get_trend(FilterParams(), granularity="month", group_by="none")
    assert len(months) == 3

    quarters = mock_client.get_trend(FilterParams(), granularity="quarter", group_by="none")
    assert len(quarters) == 1
    assert quarters[0]["period"] == "2024-Q1"

    agencies = mock_client.get_trend(FilterParams(), group_by="agency", top=10)
    assert len(agencies) == 2
    assert agencies[0]["award_total"] >= agencies[1]["award_total"]

    categories = mock_client.get_trend(FilterParams(), group_by="category", top=10)
    assert len(categories) >= 2


def test_vendor_mock_modes_and_validation(mock_client: TenderAPIClient) -> None:
    top_v = mock_client.get_vendors_top(FilterParams(), top=10)
    assert len(top_v) == 3
    assert all(v["tax_id"] != "00000000" for v in top_v)
    assert top_v[0]["award_total"] >= top_v[1]["award_total"]

    compared = mock_client.compare_vendors(FilterParams(), ["12345678", "23456789"])
    assert [v["tax_id"] for v in compared] == ["12345678", "23456789"]

    detail = mock_client.get_vendor_detail(FilterParams(), "12345678")
    assert detail["tax_id"] == "12345678"
    assert len(detail["awards"]) == 1

    with pytest.raises(APIError):
        mock_client.compare_vendors(FilterParams(), ["1", "2", "3", "4", "5", "6"])
    with pytest.raises(APIError):
        mock_client.get_vendor_detail(FilterParams(), "99999999")
    with pytest.raises(APIError):
        mock_client.search_tenders(FilterParams(year_from=2026, year_to=2024))


def test_all_seven_charts_and_empty_states(mock_client: TenderAPIClient) -> None:
    f = FilterParams()
    # #1 & #6 (Tim)
    assert isinstance(build_monthly_trend_chart(mock_client.get_trend(f, granularity="month")), go.Figure)
    assert isinstance(build_award_rate_trend_chart(mock_client.get_trend(f, granularity="quarter")), go.Figure)
    # #2, #3 & #7 (Mars)
    assert isinstance(build_top_agencies_chart(mock_client.get_trend(f, group_by="agency")), go.Figure)
    assert isinstance(build_category_share_chart(mock_client.get_trend(f, group_by="category")), go.Figure)
    df_search = build_search_results_table(mock_client.search_tenders(f))
    assert len(df_search) == 3
    # #4 & #5 (Kelly)
    vendors = mock_client.get_vendors_top(f)
    assert isinstance(build_top_vendors_chart(vendors), go.Figure)
    assert isinstance(build_vendor_compare_chart(vendors[:2]), go.Figure)
    assert len(build_vendor_compare_table(vendors[:2])) == 2
    assert len(build_vendor_awards_table(mock_client.get_vendor_detail(f, "12345678"))) == 1

    # 空資料防呆不可拋錯
    for fig in (
        build_monthly_trend_chart([]),
        build_award_rate_trend_chart([]),
        build_top_agencies_chart([]),
        build_category_share_chart([]),
        build_top_vendors_chart([]),
        build_vendor_compare_chart([]),
    ):
        assert isinstance(fig, go.Figure)
    assert build_search_results_table({"items": []}).empty
    assert build_vendor_compare_table([]).empty
    assert build_vendor_awards_table(None).empty


def test_formatters() -> None:
    assert format_ntd(186500000) == "1.86 億元"
    assert format_ntd(4350000) == "435 萬元"
    assert format_ntd(None) == "—"
    assert format_pct(0.934) == "93.4%"
    assert format_pct(None) == "—"


def test_streamlit_app_boots_and_filters_react() -> None:
    at = AppTest.from_file(str(_REPO_ROOT / "dashboard" / "app.py"), default_timeout=15)
    at.run()
    assert not at.exception

    # 測試側邊欄關鍵字篩選連動無報錯
    at.sidebar.text_input(key="filter_keyword").set_value("雲端資安").run()
    assert not at.exception

    # 測試類別篩選連動無報錯
    at.sidebar.text_input(key="filter_keyword").set_value("").run()
    at.sidebar.selectbox(key="filter_category").select("843").run()
    assert not at.exception


def _run_app_in_api_mode(monkeypatch: pytest.MonkeyPatch, failing: tuple[str, ...]) -> AppTest:
    """以 API 模式啟動 App；failing 內的端點一律失敗，其餘回傳契約 Mock。"""
    mock = TenderAPIClient(mode="mock")

    def fake_get_json(self, endpoint, params=None):
        if endpoint in failing:
            raise APIError(f"API 回傳 404：{endpoint}")
        if endpoint == "/health":
            return {"status": "ok", "database": "backup"}
        params = params or {}
        if endpoint == "/tender/vendor":
            if "tax_id" in params:
                return mock._load_mock("vendor_detail.json")
            rows = mock._load_mock("vendor_top.json")
            rows[0]["company_status"] = None
            return rows
        if endpoint == "/tender/search":
            return mock._load_mock("search.json")
        group = params.get("group_by", "none")
        return mock.get_trend(FilterParams(), granularity=params.get("granularity", "month"), group_by=group)

    monkeypatch.setenv("DASHBOARD_DATA_MODE", "api")
    monkeypatch.setattr(TenderAPIClient, "_get_json", fake_get_json)
    at = AppTest.from_file(str(_REPO_ROOT / "dashboard" / "app.py"), default_timeout=15).run()
    assert not at.exception
    return at


def test_vendor_tab_works_when_other_apis_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    at = _run_app_in_api_mode(monkeypatch, ("/tender/trend", "/tender/search"))
    assert not at.error
    assert at.multiselect(key="vendor_compare_ids").value
    assert any("商工查無" in m.value for m in at.markdown)
    # KPI、趨勢分頁、圖表 #2、#3、#7 各自提示，不中斷整頁
    assert len(at.warning) == 5


def test_other_tabs_work_when_vendor_api_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    at = _run_app_in_api_mode(monkeypatch, ("/tender/vendor",))
    assert len(at.warning) == 1
    assert any("符合條件共" in c.value for c in at.caption)


def test_api_down_shows_single_error(monkeypatch: pytest.MonkeyPatch) -> None:
    at = _run_app_in_api_mode(monkeypatch, ("/health",))
    assert len(at.error) >= 1
    assert not at.tabs


def test_mock_keyword_only_scopes_search(mock_client: TenderAPIClient) -> None:
    """Mock 與真實 API 一致：關鍵字、狀態不影響類別占比與廠商排名。"""
    kw = FilterParams(keyword="雲端資安", status="awarded")
    assert mock_client.get_trend(kw, group_by="category", top=10) == mock_client.get_trend(
        FilterParams(), group_by="category", top=10
    )
    assert mock_client.get_vendors_top(kw) == mock_client.get_vendors_top(FilterParams())


def test_keyword_scope_caption_shows_only_when_filtering() -> None:
    at = AppTest.from_file(str(_REPO_ROOT / "dashboard" / "app.py"), default_timeout=15).run()
    note = "只套用於「標案搜尋結果」"
    assert not any(note in c.value for c in at.sidebar.caption)
    at.sidebar.text_input(key="filter_keyword").set_value("系統").run()
    assert any(note in c.value for c in at.sidebar.caption)


def test_kpi_award_rate_weighted_by_award_count() -> None:
    months = [
        {"avg_award_rate": 0.9, "award_count": 300},
        {"avg_award_rate": 0.5, "award_count": 100},
        {"avg_award_rate": None, "award_count": 50},
    ]
    assert _weighted_award_rate(months) == pytest.approx(0.8)
    assert _weighted_award_rate([]) is None
    assert _weighted_award_rate([{"avg_award_rate": None, "award_count": 5}]) is None
    assert _weighted_award_rate([{"avg_award_rate": 0.9, "award_count": 0}]) is None


def test_kpi_tender_count_not_double_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    """跨月分批決標：依月份加總為 3，實際只有 2 件。"""
    calls: list[dict] = []

    def fake_get_json(self, endpoint, params=None):
        calls.append(params)
        if params["group_by"] == "category":
            return [{"tender_count": 1}, {"tender_count": 1}]
        return [{"tender_count": 2}, {"tender_count": 1}]

    monkeypatch.setattr(TenderAPIClient, "_get_json", fake_get_json)
    client = TenderAPIClient(mode="api")
    assert client.get_tender_count(FilterParams(agency="3.79.1", keyword="系統", status="failed")) == 2
    assert calls[0]["agency"] == "3.79.1"
    assert "keyword" not in calls[0] and "status" not in calls[0]


def test_kpi_tender_count_mock_matches_months(mock_client: TenderAPIClient) -> None:
    months = mock_client.get_trend(FilterParams())
    assert mock_client.get_tender_count(FilterParams()) == sum(r["tender_count"] for r in months)

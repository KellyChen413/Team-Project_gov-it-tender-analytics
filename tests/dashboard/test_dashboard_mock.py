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
    at = AppTest.from_file("dashboard/app.py", default_timeout=15)
    at.run()
    assert not at.exception

    # 測試側邊欄關鍵字篩選連動無報錯
    at.sidebar.text_input(key="filter_keyword").set_value("雲端資安").run()
    assert not at.exception

    # 測試類別篩選連動無報錯
    at.sidebar.text_input(key="filter_keyword").set_value("").run()
    at.sidebar.selectbox(key="filter_category").select("843").run()
    assert not at.exception

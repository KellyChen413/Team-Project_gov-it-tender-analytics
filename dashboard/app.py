"""政府資訊服務採購標案與商機分析系統 — Streamlit 主應用程式（WBS 5.4.1，負責人：Kelly）。

啟動方式（於專案根目錄執行）：
    streamlit run dashboard/app.py

架構分工（規劃書 v1.3 / SD 第 11 節）：
- 共用框架、側邊欄篩選與 API 客戶端：Kelly（5.4.1 #56）
- 圖表 #4、#5（廠商排名、廠商比較與明細）：Kelly（5.4.4 #59）→ dashboard/charts_vendor.py
- 圖表 #2、#3、#7（機關、類別、搜尋表格）：Mars（5.4.2 #57）→ dashboard/charts_search.py
- 圖表 #1、#6（月度趨勢、決標率趨勢）：Tim（5.4.3 #58）→ dashboard/charts_trend.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# 確保以 `streamlit run dashboard/app.py` 執行時能正確匯入 dashboard.*
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import streamlit as st

from dashboard.api_client import (
    CATEGORY_OPTIONS,
    DEFAULT_API_BASE_URL,
    APIError,
    FilterParams,
    TenderAPIClient,
)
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

STATUS_LABELS: dict[str, str] = {
    "": "全部狀態",
    "awarded": "已決標（awarded）",
    "open": "招標中（open）",
    "failed": "流標／廢標（failed）",
}


def _inject_styles() -> None:
    st.markdown(
        """
        <style>
        .block-container { padding-top: 1.4rem; padding-bottom: 2rem; }
        .dash-badge {
            display: inline-block;
            padding: 2px 10px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
            vertical-align: middle;
            margin-left: 8px;
        }
        .dash-badge.mock { background: #fef3c7; color: #92400e; }
        .dash-badge.api { background: #dcfce7; color: #166534; }
        div[data-testid="stMetric"] {
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 10px;
            padding: 12px 16px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_sidebar() -> tuple[TenderAPIClient, FilterParams]:
    """繪製左側共用篩選列（日期區間、機關、標案類別、關鍵字與資料來源切換）。"""
    st.sidebar.header("篩選條件與資料來源")

    default_mode = os.getenv("DASHBOARD_DATA_MODE", "mock").lower()
    mode_idx = 1 if default_mode == "api" else 0
    mode_choice = st.sidebar.radio(
        "資料來源模式",
        options=["mock", "api"],
        index=mode_idx,
        format_func=lambda m: "Mock 假資料（docs/api/mock）" if m == "mock" else "真實 FastAPI 服務",
        key="data_mode",
    )

    base_url = DEFAULT_API_BASE_URL
    if mode_choice == "api":
        base_url = st.sidebar.text_input(
            "API 位址（API_BASE_URL）",
            value=DEFAULT_API_BASE_URL,
            key="api_base_url",
        )

    client = TenderAPIClient(mode=mode_choice, base_url=base_url)

    # 檢查 /health 狀態
    try:
        health = client.get_health()
        db_name = health.get("database", "unknown")
        if mode_choice == "mock":
            st.sidebar.caption("狀態：Mock 離線模式（依 docs/api_contract.md 模擬篩選）")
        else:
            st.sidebar.success(f"API 連線正常｜資料庫：{db_name}")
    except APIError as exc:
        st.sidebar.error(f"API 尚未就緒：{exc}")

    st.sidebar.divider()

    # 1. 日期區間（年度）
    year_from, year_to = st.sidebar.slider(
        "公告年度區間",
        min_value=2024,
        max_value=2026,
        value=(2024, 2026),
        key="filter_years",
    )

    # 2. 招標機關
    agency_pairs = client.get_agency_options()
    agency_codes = [""] + [code for code, _ in agency_pairs]
    agency_name_map = {"": "全部機關", **{code: f"{name}（{code}）" for code, name in agency_pairs}}
    selected_agency = st.sidebar.selectbox(
        "招標機關",
        options=agency_codes,
        format_func=lambda c: agency_name_map.get(c, c),
        key="filter_agency",
    )

    # 3. 標案類別
    category_codes = [""] + list(CATEGORY_OPTIONS.keys())
    selected_category = st.sidebar.selectbox(
        "標的分類（資訊服務類）",
        options=category_codes,
        format_func=lambda c: "全部類別" if c == "" else f"{c} {CATEGORY_OPTIONS[c]}",
        key="filter_category",
    )

    # 4. 關鍵字與狀態
    keyword = st.sidebar.text_input(
        "關鍵字搜尋",
        placeholder="輸入標案名稱、機關、案號或廠商...",
        key="filter_keyword",
    )
    selected_status = st.sidebar.selectbox(
        "標案狀態",
        options=list(STATUS_LABELS.keys()),
        format_func=lambda s: STATUS_LABELS[s],
        key="filter_status",
    )

    if st.sidebar.button("重設全部篩選", use_container_width=True):
        for k in ("filter_years", "filter_agency", "filter_category", "filter_keyword", "filter_status"):
            if k in st.session_state:
                del st.session_state[k]
        st.rerun()

    filters = FilterParams(
        year_from=int(year_from),
        year_to=int(year_to),
        agency=selected_agency or None,
        category=selected_category or None,
        keyword=keyword.strip() or None,
        status=selected_status or None,
    )
    return client, filters


def _render_kpi_summary(trend_months: list[dict], search_payload: dict) -> None:
    """頂部 KPI 摘要列（依目前篩選結果即時連動）。"""
    if trend_months:
        tender_cnt = sum(int(r.get("tender_count") or 0) for r in trend_months)
        award_total = sum(float(r.get("award_total") or 0) for r in trend_months)
        budget_total = sum(float(r.get("budget_total") or 0) for r in trend_months)
        rates = [float(r["avg_award_rate"]) for r in trend_months if r.get("avg_award_rate") is not None]
        avg_rate = sum(rates) / len(rates) if rates else None
    else:
        items = search_payload.get("items", [])
        tender_cnt = int(search_payload.get("total") or len(items))
        award_total = sum(float(it.get("award_amount") or 0) for it in items)
        budget_total = sum(float(it.get("budget_amount") or 0) for it in items)
        rates = [float(it["award_rate"]) for it in items if it.get("award_rate") is not None]
        avg_rate = sum(rates) / len(rates) if rates else None

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("標案件數（區間合計）", f"{tender_cnt:,} 件")
    c2.metric("決標總額", format_ntd(award_total, compact=True))
    c3.metric("預算總額", format_ntd(budget_total, compact=True))
    c4.metric("平均決標率", format_pct(avg_rate))


def _render_vendor_tab(client: TenderAPIClient, filters: FilterParams) -> None:
    """得標廠商分析分頁（Kelly · 5.4.4 圖表 #4、#5 與單一廠商明細）。"""
    top_n = st.slider("排行顯示家數（Top N）", min_value=3, max_value=20, value=10, key="vendor_top_n")
    vendors_top = client.get_vendors_top(filters, top=top_n)

    # 圖表 #4：前 10 大得標廠商
    st.plotly_chart(build_top_vendors_chart(vendors_top), use_container_width=True)

    st.divider()
    st.subheader("廠商比較與明細分析（圖表 #5）")

    if not vendors_top:
        st.info("目前篩選條件下查無得標廠商資料，請放寬左側篩選條件。")
        return

    vendor_label_map = {str(v["tax_id"]): f"{v['name']}（{v['tax_id']}）" for v in vendors_top}
    all_tax_ids = list(vendor_label_map.keys())
    default_compare = all_tax_ids[: min(3, len(all_tax_ids))]

    selected_tax_ids = st.multiselect(
        "選擇欲比較之廠商（最多 5 家，對應 `/tender/vendor?tax_ids=...`）",
        options=all_tax_ids,
        default=default_compare,
        max_selections=5,
        format_func=lambda tid: vendor_label_map.get(tid, tid),
        key="vendor_compare_ids",
    )

    compared = client.compare_vendors(filters, selected_tax_ids) if selected_tax_ids else []
    st.plotly_chart(build_vendor_compare_chart(compared), use_container_width=True)

    if compared:
        st.caption("比較廠商商工與得標摘要表")
        st.dataframe(build_vendor_compare_table(compared), use_container_width=True, hide_index=True)

    # 單一廠商得標明細展開
    with st.expander("檢視單一廠商歷次得標明細（`/tender/vendor?tax_id=...`）", expanded=False):
        detail_tid = st.selectbox(
            "選擇廠商",
            options=all_tax_ids,
            format_func=lambda tid: vendor_label_map.get(tid, tid),
            key="vendor_detail_tid",
        )
        if detail_tid:
            try:
                detail = client.get_vendor_detail(filters, detail_tid)
                d1, d2, d3, d4 = st.columns(4)
                d1.metric("統編", detail.get("tax_id", "—"))
                d2.metric("商工狀態", detail.get("company_status") or "非公司型態")
                d3.metric("資本額", format_ntd(detail.get("capital_amount"), compact=True))
                d4.metric("得標總額", format_ntd(detail.get("award_total"), compact=True))
                awards_df = build_vendor_awards_table(detail)
                if awards_df.empty:
                    st.info("此廠商於目前篩選條件下無明細案件。")
                else:
                    st.dataframe(awards_df, use_container_width=True, hide_index=True)
            except APIError as exc:
                st.warning(str(exc))


def _render_trend_tab(client: TenderAPIClient, filters: FilterParams, trend_months: list[dict]) -> None:
    """採購趨勢分析分頁（Tim · 5.4.3 圖表 #1、#6）。"""
    st.plotly_chart(build_monthly_trend_chart(trend_months), use_container_width=True)

    gran = st.radio(
        "圖表 #6 決標率趨勢時間粒度",
        options=["quarter", "month", "year"],
        horizontal=True,
        format_func=lambda g: {"quarter": "按季（預設）", "month": "按月", "year": "按年"}[g],
        key="trend_rate_granularity",
    )
    trend_rate = client.get_trend(filters, granularity=gran, group_by="none")
    st.plotly_chart(build_award_rate_trend_chart(trend_rate), use_container_width=True)


def _render_search_tab(client: TenderAPIClient, filters: FilterParams, search_payload: dict) -> None:
    """機關、類別與標案搜尋分頁（Mars · 5.4.2 圖表 #2、#3、#7）。"""
    c_left, c_right = st.columns(2)
    with c_left:
        top_agencies = client.get_trend(filters, group_by="agency", top=10)
        st.plotly_chart(build_top_agencies_chart(top_agencies), use_container_width=True)
    with c_right:
        cat_rows = client.get_trend(filters, group_by="category", top=10)
        st.plotly_chart(build_category_share_chart(cat_rows), use_container_width=True)

    st.divider()
    st.subheader("圖表 #7｜標案搜尋結果（`/tender/search`）")
    s1, s2 = st.columns([2, 1])
    with s1:
        sort_by = st.selectbox(
            "排序欄位",
            options=["announce_date", "budget_amount", "award_amount"],
            format_func=lambda x: {
                "announce_date": "公告日期",
                "budget_amount": "預算金額",
                "award_amount": "決標金額",
            }[x],
            key="search_sort_by",
        )
    with s2:
        order_by = st.selectbox(
            "排序方向",
            options=["desc", "asc"],
            format_func=lambda x: "由大到小／最新優先" if x == "desc" else "由小到大／最舊優先",
            key="search_order_by",
        )

    payload = (
        search_payload
        if sort_by == "announce_date" and order_by == "desc"
        else client.search_tenders(filters, sort=sort_by, order=order_by, page=1, page_size=50)
    )
    df = build_search_results_table(payload)
    st.caption(f"符合條件共 {payload.get('total', len(df)):,} 筆（本頁顯示 {len(df)} 筆）")
    if df.empty:
        st.info("目前篩選條件下無符合標案。")
    else:
        st.dataframe(df, use_container_width=True, hide_index=True)


def main() -> None:
    st.set_page_config(
        page_title="政府資訊服務採購標案與商機分析系統",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _inject_styles()

    client, filters = _render_sidebar()

    badge_cls = "mock" if client.mode == "mock" else "api"
    badge_txt = "Mock 預覽模式" if client.mode == "mock" else "即時 API 模式"
    st.markdown(
        f"## 政府資訊服務採購標案與商機分析系統"
        f"<span class='dash-badge {badge_cls}'>{badge_txt}</span>",
        unsafe_allow_html=True,
    )
    st.caption(
        f"篩選範圍：{filters.year_from}–{filters.year_to} 年"
        f" ｜ 機關：{filters.agency or '全部'}"
        f" ｜ 類別：{filters.category or '全部'}"
        f" ｜ 關鍵字：{filters.keyword or '無'}"
    )

    try:
        trend_months = client.get_trend(filters, granularity="month", group_by="none")
        search_payload = client.search_tenders(filters, page=1, page_size=50)
    except APIError as exc:
        st.error(f"資料載入失敗：{exc}")
        st.info("若後端 FastAPI 尚未啟動，請於左側切換至「Mock 假資料」模式預覽。")
        return

    _render_kpi_summary(trend_months, search_payload)
    st.markdown("")

    tab_vendor, tab_trend, tab_search = st.tabs(
        [
            "🏢 得標廠商分析（#4 #5 · Kelly）",
            "📈 採購趨勢分析（#1 #6 · Tim）",
            "🔎 機關、類別與標案搜尋（#2 #3 #7 · Mars）",
        ]
    )

    with tab_vendor:
        _render_vendor_tab(client, filters)
    with tab_trend:
        _render_trend_tab(client, filters, trend_months)
    with tab_search:
        _render_search_tab(client, filters, search_payload)


if __name__ == "__main__":
    main()

"""政府資訊服務採購標案與商機分析系統 — Streamlit 主應用程式（WBS 5.4.1，負責人：Kelly）。

啟動方式（於專案根目錄執行）：
    streamlit run dashboard/app.py

定稿設計：B 深灰藍霧灰 × Swiss 細線排版（Operate 模式）
- 主色 `#232A3A`、底色 `#EEF1F5`、次色 `#6B7F9E` / `#A8B4C4`，無亮藍、無漸層、無玻璃擬態、無 emoji。
- 字級比例：頁面標題 34px、節標題 24px、主數字 30px、標籤與內文 17px、廠商名 16px、附註 15px。
- 共用框架、側邊欄篩選與 API 客戶端：Kelly（5.4.1 #56）
- 圖表 #4、#5（廠商排名、Airtable 風格比較表與明細）：Kelly（5.4.4 #59）→ dashboard/charts_vendor.py
- 圖表 #2、#3、#7（機關、類別、搜尋表格）：Mars（5.4.2 #57）→ dashboard/charts_search.py
- 圖表 #1、#6（月度趨勢、決標率趨勢）：Tim（5.4.3 #58）→ dashboard/charts_trend.py
"""

from __future__ import annotations

import html
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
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
    STATUS_NOT_FOUND,
    build_top_vendors_chart,
    build_vendor_awards_table,
    render_vendor_compare_airtable_html,
)

STATUS_LABELS: dict[str, str] = {
    "": "全部狀態",
    "awarded": "已決標",
    "open": "招標中",
    "failed": "流標／廢標",
}


def _inject_styles() -> None:
    """注入定稿純自訂 CSS：B 深灰藍霧灰 × Swiss 細線排版與精準字級比例。"""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Noto+Sans+TC:wght@400;500;600;700&display=swap');

        :root {
            --primary: #232A3A;
            --bg-canvas: #EEF1F5;
            --bg-sidebar: #E6EBF1;
            --surface: #FFFFFF;
            --sec-mid: #6B7F9E;
            --sec-soft: #A8B4C4;
            --line: #CFD7E2;
            --line-soft: #DCE2EB;
            --font-sans: 'Inter', 'Noto Sans TC', 'Microsoft JhengHei', 'PingFang TC', sans-serif;
        }

        /* 全域字體、內文 17px、等寬數字 */
        html, body, [class*="css"], .stApp {
            font-family: var(--font-sans) !important;
            color: var(--primary);
            font-size: 17px;
            font-variant-numeric: tabular-nums;
        }
        .stApp, [data-testid="stAppViewContainer"] {
            background-color: var(--bg-canvas) !important;
        }

        /* 隱藏 Streamlit 頂部彩虹線與 Deploy 按鈕 */
        [data-testid="stDecoration"] { display: none !important; }
        [data-testid="stDeployButton"],
        [data-testid="stAppDeployButton"],
        .stAppDeployButton { display: none !important; }
        header[data-testid="stHeader"] {
            background: transparent !important;
            height: 2.0rem !important;
        }

        /* 主區容器留白（配合 1440px 寬螢幕與 304px 側邊欄） */
        .block-container {
            padding-top: 1.15rem !important;
            padding-bottom: 3rem !important;
            padding-left: 2.2rem !important;
            padding-right: 2.2rem !important;
            max-width: 1160px !important;
        }

        /* ================= 左側篩選列（Swiss 細線兩分組） ================= */
        section[data-testid="stSidebar"] {
            width: 304px !important;
            min-width: 304px !important;
            background-color: var(--bg-sidebar) !important;
            border-right: 1px solid var(--line) !important;
        }
        section[data-testid="stSidebar"] > div:first-child {
            padding-top: 1.25rem !important;
            padding-left: 1.15rem !important;
            padding-right: 1.15rem !important;
        }
        section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
            gap: 0.7rem !important;
        }

        .sb-head {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding-bottom: 10px;
            margin-bottom: 6px;
            border-bottom: 2px solid var(--primary);
        }
        .sb-title {
            font-size: 17px;
            font-weight: 700;
            color: var(--primary);
            letter-spacing: -0.01em;
        }
        .sb-conn {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 15px;
            font-weight: 500;
            color: var(--sec-mid);
            white-space: nowrap;
        }
        .sb-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            display: inline-block;
            background: var(--sec-mid);
        }
        .sb-dot.ok { background: var(--primary); }
        .sb-dot.err {
            background: transparent;
            border: 1.5px solid var(--primary);
        }

        .sb-group-label {
            font-size: 15px;
            font-weight: 700;
            color: var(--sec-mid);
            letter-spacing: 0.04em;
            margin: 4px 0 2px 0;
        }
        .sb-group-label.spaced {
            margin-top: 10px;
            padding-top: 14px;
            border-top: 1px solid var(--line);
        }

        /* 標籤 17px */
        section[data-testid="stSidebar"] label,
        section[data-testid="stSidebar"] label p,
        [data-testid="stWidgetLabel"] label,
        [data-testid="stWidgetLabel"] p {
            font-size: 17px !important;
            font-weight: 600 !important;
            color: var(--primary) !important;
            line-height: 1.35 !important;
        }
        [data-testid="stWidgetLabel"] {
            margin-bottom: 4px !important;
        }

        /* Selectbox / TextInput 統一細線質感與 16px 字體 */
        div[data-baseweb="select"] > div,
        div[data-baseweb="input"] > div {
            background-color: var(--surface) !important;
            border: 1px solid var(--sec-soft) !important;
            border-radius: 4px !important;
            min-height: 40px !important;
            font-size: 16px !important;
            color: var(--primary) !important;
            box-shadow: none !important;
            transition: border-color 150ms ease !important;
        }
        div[data-baseweb="select"] > div:hover,
        div[data-baseweb="input"] > div:hover {
            border-color: var(--sec-mid) !important;
        }
        div[data-baseweb="select"] > div:focus-within,
        div[data-baseweb="input"] > div:focus-within {
            border-color: var(--primary) !important;
            box-shadow: 0 0 0 1px var(--primary) !important;
        }
        div[data-baseweb="input"] input,
        div[data-baseweb="select"] span,
        div[data-baseweb="select"] input {
            font-size: 16px !important;
            color: var(--primary) !important;
        }
        div[data-baseweb="input"] input::placeholder {
            color: var(--sec-mid) !important;
            font-size: 15px !important;
        }

        /* Slider 覆寫為深灰藍 #232A3A（全面去紅） */
        div[data-testid="stSlider"] div[role="slider"] {
            background-color: var(--primary) !important;
            border: 2px solid var(--surface) !important;
            box-shadow: 0 0 0 1px var(--primary) !important;
            width: 14px !important;
            height: 14px !important;
        }
        div[data-testid="stSlider"] div[data-baseweb="slider"] > div > div {
            background-color: var(--sec-soft) !important;
            height: 3px !important;
        }
        div[data-testid="stSlider"] div[data-baseweb="slider"] > div > div > div {
            background-color: var(--primary) !important;
        }
        div[data-testid="stSliderThumbValue"],
        div[data-testid="stSliderTickBarMin"],
        div[data-testid="stSliderTickBarMax"] {
            color: var(--primary) !important;
            font-weight: 600 !important;
            font-size: 15px !important;
            font-variant-numeric: tabular-nums !important;
        }

        /* Radio 圓點覆寫為深灰藍 */
        div[role="radiogroup"] label[data-baseweb="radio"] > div:first-child {
            border-color: var(--sec-mid) !important;
            background-color: var(--surface) !important;
        }
        div[role="radiogroup"] label[data-baseweb="radio"]:has(input:checked) > div:first-child,
        div[role="radiogroup"] label[data-baseweb="radio"][aria-checked="true"] > div:first-child {
            border-color: var(--primary) !important;
            background-color: var(--primary) !important;
        }
        div[role="radiogroup"] label p {
            font-size: 16px !important;
            font-weight: 500 !important;
            color: var(--primary) !important;
        }

        /* Multiselect 標籤：深灰藍霧灰單色、完整顯示 16px 廠商名不截斷 */
        span[data-baseweb="tag"] {
            background-color: var(--bg-canvas) !important;
            color: var(--primary) !important;
            border: 1px solid var(--sec-soft) !important;
            border-radius: 3px !important;
            max-width: none !important;
            height: auto !important;
            padding: 3px 8px !important;
        }
        span[data-baseweb="tag"] span {
            max-width: none !important;
            overflow: visible !important;
            text-overflow: clip !important;
            white-space: nowrap !important;
            font-size: 15px !important;
            font-weight: 600 !important;
            color: var(--primary) !important;
        }
        span[data-baseweb="tag"] svg {
            fill: var(--sec-mid) !important;
        }

        /* 重設按鈕：完整文字、不裁切 */
        section[data-testid="stSidebar"] button[kind="secondary"],
        button[data-testid="stBaseButton-secondary"] {
            background-color: var(--surface) !important;
            border: 1px solid var(--sec-soft) !important;
            border-radius: 4px !important;
            color: var(--primary) !important;
            font-size: 16px !important;
            font-weight: 600 !important;
            padding: 0.5rem 0.9rem !important;
            min-height: 42px !important;
            white-space: nowrap !important;
        }
        section[data-testid="stSidebar"] button[kind="secondary"]:hover,
        button[data-testid="stBaseButton-secondary"]:hover {
            background-color: var(--primary) !important;
            border-color: var(--primary) !important;
            color: var(--surface) !important;
        }
        section[data-testid="stSidebar"] button[kind="secondary"] p,
        button[data-testid="stBaseButton-secondary"] p {
            font-size: 16px !important;
            font-weight: 600 !important;
        }

        /* 折疊區（側邊欄系統連線 & 單一廠商明細） */
        [data-testid="stExpander"] {
            background-color: var(--surface) !important;
            border: 1px solid var(--line) !important;
            border-radius: 4px !important;
        }
        section[data-testid="stSidebar"] [data-testid="stExpander"] {
            background-color: transparent !important;
            border: 1px solid var(--line) !important;
            margin-top: 6px !important;
        }
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] summary p {
            font-size: 16px !important;
            font-weight: 600 !important;
            color: var(--primary) !important;
        }

        /* ================= 主區頁首（頁面標題 34px，最大） ================= */
        .page-masthead {
            display: flex;
            justify-content: space-between;
            align-items: flex-end;
            gap: 16px;
            margin-bottom: 18px;
            padding-bottom: 14px;
            border-bottom: 1px solid var(--line);
        }
        .stMarkdown h1.page-title,
        h1.page-title {
            margin: 0 !important;
            padding: 0 !important;
            font-size: 34px !important;
            font-weight: 700 !important;
            color: var(--primary) !important;
            letter-spacing: -0.025em !important;
            line-height: 1.2 !important;
        }
        .page-meta {
            margin-top: 8px;
            font-size: 15px;
            color: var(--sec-mid);
            font-variant-numeric: tabular-nums;
            line-height: 1.4;
        }
        .page-meta b {
            color: var(--primary);
            font-weight: 600;
        }
        .source-tag {
            display: inline-flex;
            align-items: center;
            gap: 7px;
            padding: 5px 12px;
            border-radius: 3px;
            font-size: 15px;
            font-weight: 600;
            white-space: nowrap;
            border: 1px solid var(--line);
            background: var(--surface);
            color: var(--primary);
        }

        /* ================= Swiss 細線單條 KPI 帶 ================= */
        .swiss-kpi {
            display: flex;
            align-items: stretch;
            background: var(--surface);
            border-top: 2px solid var(--primary);
            border-bottom: 1px solid var(--line);
            border-left: 1px solid var(--line-soft);
            border-right: 1px solid var(--line-soft);
            margin-bottom: 20px;
        }
        .swiss-kpi-main {
            flex: 0 0 auto;
            min-width: 280px;
            padding: 16px 28px 18px 22px;
            border-right: 1px solid var(--line);
            text-align: left;
        }
        .swiss-kpi-label {
            font-size: 17px;
            font-weight: 600;
            color: var(--sec-mid);
            line-height: 1.3;
            margin-bottom: 6px;
        }
        .swiss-kpi-num {
            font-size: 30px;
            font-weight: 700;
            color: var(--primary);
            letter-spacing: -0.02em;
            line-height: 1.15;
            font-variant-numeric: tabular-nums;
        }
        .swiss-kpi-unit {
            font-size: 17px;
            font-weight: 500;
            color: var(--sec-mid);
            margin-left: 5px;
        }
        .swiss-kpi-notes {
            flex: 1 1 auto;
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            align-items: center;
        }
        .swiss-kpi-note {
            padding: 16px 22px;
            border-right: 1px solid var(--line-soft);
            text-align: left;
        }
        .swiss-kpi-note:last-child {
            border-right: 0;
        }
        .swiss-note-k {
            font-size: 15px;
            font-weight: 500;
            color: var(--sec-mid);
            margin-bottom: 4px;
            line-height: 1.3;
        }
        .swiss-note-v {
            font-size: 15px;
            font-weight: 700;
            color: var(--primary);
            font-variant-numeric: tabular-nums;
            line-height: 1.35;
        }

        /* ================= 頂部頁籤（標籤 17px、無 emoji、深灰藍細線） ================= */
        div[data-testid="stTabs"] [data-baseweb="tab-list"] {
            gap: 28px !important;
            border-bottom: 1px solid var(--line) !important;
            background: transparent !important;
            margin-bottom: 18px !important;
        }
        /* 1.51–1.6x 用 button[data-baseweb="tab"]；1.68 起改為 [data-testid="stTab"]，兩組並列 */
        div[data-testid="stTabs"] button[data-baseweb="tab"],
        div[data-testid="stTabs"] [data-testid="stTab"] {
            padding: 0.55rem 0.1rem 0.75rem !important;
            background: transparent !important;
            color: var(--sec-mid) !important;
            border: 0 !important;
        }
        div[data-testid="stTabs"] button[data-baseweb="tab"] p,
        div[data-testid="stTabs"] [data-testid="stTab"] p {
            font-size: 17px !important;
            font-weight: 600 !important;
        }
        div[data-testid="stTabs"] button[data-baseweb="tab"]:hover,
        div[data-testid="stTabs"] [data-testid="stTab"]:hover {
            color: var(--primary) !important;
        }
        div[data-testid="stTabs"] button[data-baseweb="tab"][aria-selected="true"],
        div[data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"] {
            color: var(--primary) !important;
        }
        div[data-testid="stTabs"] [data-baseweb="tab-highlight"] {
            background-color: var(--primary) !important;
            height: 2px !important;
        }
        /* 1.68 沒有 tab-highlight，選取底線改畫在分頁本身；排除舊版 button 以免和 tab-highlight 疊成兩條 */
        div[data-testid="stTabs"] [data-testid="stTab"]:not([data-baseweb="tab"]) {
            border-bottom: 2px solid transparent !important;
        }
        div[data-testid="stTabs"] [data-testid="stTab"]:not([data-baseweb="tab"])[aria-selected="true"] {
            border-bottom-color: var(--primary) !important;
        }

        /* ================= Swiss 細線圖表節區塊 ================= */
        div[data-testid="stVerticalBlockBorderWrapper"],
        div[class*="st-key-panel_"] {
            background-color: var(--surface) !important;
            border: 1px solid var(--line) !important;
            border-top: 2px solid var(--primary) !important;
            border-radius: 2px !important;
            padding: 20px 24px 18px !important;
            box-shadow: none !important;
            margin-bottom: 18px !important;
        }
        .section-heading {
            font-size: 24px !important;
            font-weight: 700 !important;
            color: var(--primary) !important;
            letter-spacing: -0.015em;
            line-height: 1.3;
            margin: 0 !important;
        }
        .section-num {
            color: var(--sec-mid);
            font-weight: 600;
            margin-right: 4px;
            font-variant-numeric: tabular-nums;
        }
        .section-note {
            font-size: 15px !important;
            color: var(--sec-mid) !important;
            margin: 5px 0 12px 0 !important;
            line-height: 1.45;
        }

        /* ================= Airtable 風格廠商比較表（圖表 #5） ================= */
        .at-table-wrap {
            width: 100%;
            overflow-x: auto;
            border: 1px solid var(--line);
            border-radius: 2px;
            margin-top: 10px;
            margin-bottom: 14px;
            background: var(--surface);
        }
        .at-table {
            width: 100%;
            border-collapse: collapse;
            font-variant-numeric: tabular-nums;
        }
        .at-table thead th {
            background: #F4F6F9;
            color: var(--sec-mid);
            font-size: 15px;
            font-weight: 600;
            text-align: left;
            padding: 11px 10px;
            border-bottom: 1px solid var(--line);
            border-right: 1px solid var(--line-soft);
            white-space: nowrap;
        }
        .at-table thead th:last-child { border-right: 0; }
        .at-table tbody td {
            padding: 12px 10px;
            border-bottom: 1px solid var(--line-soft);
            border-right: 1px solid #EDF0F5;
            vertical-align: middle;
            color: var(--primary);
            font-size: 15px;
            line-height: 1.4;
        }
        .at-table tbody td:last-child { border-right: 0; }
        .at-table tbody tr:last-child td { border-bottom: 0; }
        .at-table tbody tr:hover td { background: #F7F9FB; }

        .at-table th.at-idx,
        .at-table td.at-idx {
            width: 34px;
            text-align: center;
            color: var(--sec-mid);
            font-weight: 600;
        }
        .at-table td.at-vendor {
            font-size: 16px;
            font-weight: 600;
            color: var(--primary);
            white-space: nowrap;
        }
        .at-table td.at-mono {
            color: var(--sec-mid);
            white-space: nowrap;
        }
        .at-table th.at-num,
        .at-table td.at-num {
            text-align: right;
            white-space: nowrap;
        }
        .at-table td.at-total {
            text-align: right;
            min-width: 112px;
            white-space: nowrap;
        }
        .at-total-val {
            font-size: 16px;
            font-weight: 700;
            color: var(--primary);
            margin-bottom: 5px;
        }
        .at-bar-track {
            width: 100%;
            height: 4px;
            background: var(--bg-canvas);
            overflow: hidden;
        }
        .at-bar-fill {
            height: 100%;
        }
        .at-table td.at-rate {
            font-size: 16px;
            font-weight: 600;
        }
        .at-chip {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 3px;
            background: var(--bg-canvas);
            border: 1px solid var(--line);
            color: var(--primary);
            font-size: 15px;
            white-space: nowrap;
        }
        .at-table td.at-agency {
            color: var(--sec-mid);
            font-size: 15px;
            white-space: normal;
            min-width: 135px;
        }
        .at-empty {
            padding: 20px;
            border: 1px dashed var(--sec-soft);
            color: var(--sec-mid);
            font-size: 16px;
            text-align: center;
        }

        /* 單一廠商明細內的小指標卡 */
        div[data-testid="stMetric"] {
            background: var(--bg-canvas) !important;
            border: 1px solid var(--line) !important;
            border-radius: 2px !important;
            padding: 12px 14px !important;
        }
        div[data-testid="stMetricLabel"] p {
            font-size: 15px !important;
            color: var(--sec-mid) !important;
            font-weight: 600 !important;
        }
        div[data-testid="stMetricValue"] {
            font-size: 20px !important;
            color: var(--primary) !important;
            font-variant-numeric: tabular-nums !important;
        }

        /* Streamlit caption 統一 15px 附註 */
        [data-testid="stCaptionContainer"] p {
            font-size: 15px !important;
            color: var(--sec-mid) !important;
        }

        @media (max-width: 1120px) {
            .swiss-kpi { flex-direction: column; }
            .swiss-kpi-main { border-right: 0; border-bottom: 1px solid var(--line); }
            .swiss-kpi-notes { grid-template-columns: repeat(3, 1fr); }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _split_num_unit(formatted: str) -> tuple[str, str]:
    """將格式化數值拆成「數字」與「單位」以便做字號對比。"""
    s = str(formatted or "—").strip()
    if " " in s:
        num, unit = s.rsplit(" ", 1)
        return num, unit
    if s.endswith("%"):
        return s[:-1], "%"
    return s, ""


def _render_sidebar() -> tuple[TenderAPIClient, FilterParams, dict]:
    """繪製左側兩分組篩選列：「時間／範圍」與「找什麼」，系統連線收於底部。"""
    default_mode = os.getenv("DASHBOARD_DATA_MODE", "mock").lower()
    current_mode = st.session_state.get("data_mode", "api" if default_mode == "api" else "mock")
    current_url = st.session_state.get("api_base_url", DEFAULT_API_BASE_URL)

    client = TenderAPIClient(mode=current_mode, base_url=current_url)
    health_ok = True
    health_msg = "Mock 模式"
    health_info: dict = {"status": "ok", "database": "mock"}
    try:
        health_info = client.get_health()
        if current_mode == "api":
            health_msg = f"API · {health_info.get('database', 'ok')}"
        else:
            health_msg = "Mock 模式"
    except APIError as exc:
        health_ok = False
        health_msg = "API 未連線"
        health_info = {"status": "error", "detail": str(exc)}

    dot_cls = "" if current_mode == "mock" else ("ok" if health_ok else "err")
    st.sidebar.markdown(
        f"<div class='sb-head'>"
        f"<span class='sb-title'>篩選條件</span>"
        f"<span class='sb-conn'><span class='sb-dot {dot_cls}'></span>{html.escape(health_msg)}</span>"
        f"</div>",
        unsafe_allow_html=True,
    )

    # 分組 1：時間／範圍
    st.sidebar.markdown("<div class='sb-group-label'>時間／範圍</div>", unsafe_allow_html=True)
    year_from, year_to = st.sidebar.slider(
        "公告年度區間",
        min_value=2024,
        max_value=2026,
        value=(2024, 2026),
        key="filter_years",
    )

    agency_pairs = client.get_agency_options()
    agency_codes = [""] + [code for code, _ in agency_pairs]
    agency_name_map = {"": "全部機關", **{code: f"{name}（{code}）" for code, name in agency_pairs}}
    selected_agency = st.sidebar.selectbox(
        "招標機關",
        options=agency_codes,
        format_func=lambda c: agency_name_map.get(c, c),
        key="filter_agency",
    )

    category_codes = [""] + list(CATEGORY_OPTIONS.keys())
    selected_category = st.sidebar.selectbox(
        "標的分類（資訊服務類）",
        options=category_codes,
        format_func=lambda c: "全部類別" if c == "" else f"{c} {CATEGORY_OPTIONS[c]}",
        key="filter_category",
    )

    # 分組 2：找什麼
    st.sidebar.markdown("<div class='sb-group-label spaced'>找什麼</div>", unsafe_allow_html=True)
    keyword = st.sidebar.text_input(
        "標案名稱關鍵字",
        placeholder="例：系統、資安…",
        key="filter_keyword",
    )
    selected_status = st.sidebar.selectbox(
        "標案狀態",
        options=list(STATUS_LABELS.keys()),
        format_func=lambda s: STATUS_LABELS[s],
        key="filter_status",
    )
    if keyword.strip() or selected_status:
        st.sidebar.caption("關鍵字與標案狀態只套用於「標案搜尋結果」表格，上方指標與圖表為全部資料。")

    if st.sidebar.button("重設全部篩選", width="stretch"):
        for k in ("filter_years", "filter_agency", "filter_category", "filter_keyword", "filter_status"):
            if k in st.session_state:
                del st.session_state[k]
        st.rerun()

    # 底部折疊：資料來源切換與 /health 檢查
    with st.sidebar.expander("資料來源與連線設定", expanded=False):
        mode_idx = 1 if default_mode == "api" else 0
        mode_choice = st.radio(
            "資料來源模式",
            options=["mock", "api"],
            index=mode_idx,
            format_func=lambda m: "Mock 假資料" if m == "mock" else "真實 FastAPI 服務",
            key="data_mode",
        )
        base_url = DEFAULT_API_BASE_URL
        if mode_choice == "api":
            base_url = st.text_input(
                "API 位址（API_BASE_URL）",
                value=DEFAULT_API_BASE_URL,
                key="api_base_url",
            )
        if mode_choice != current_mode or base_url != current_url:
            client = TenderAPIClient(mode=mode_choice, base_url=base_url)
            try:
                health_info = client.get_health()
                health_ok = True
            except APIError as exc:
                health_ok = False
                health_info = {"status": "error", "detail": str(exc)}

        if mode_choice == "mock":
            st.caption("目前以本機契約假資料模擬篩選連動。")
        elif health_ok:
            st.success(f"API 連線正常（資料庫：{health_info.get('database', 'unknown')}）")
        else:
            st.error(f"API 尚未就緒：{health_info.get('detail', '無法連線')}")

    filters = FilterParams(
        year_from=int(year_from),
        year_to=int(year_to),
        agency=selected_agency or None,
        category=selected_category or None,
        keyword=keyword.strip() or None,
        status=selected_status or None,
    )
    return client, filters, health_info


@contextmanager
def _api_guard() -> Iterator[None]:
    """單一區塊的 API 失敗只在該區塊提示，不影響其他圖表。"""
    try:
        yield
    except APIError as exc:
        st.warning(f"此區塊資料載入失敗：{exc}")


def _weighted_award_rate(trend_months: list[dict]) -> float | None:
    """全區間平均決標率：以每月決標公告數加權，避免件數少的月份權重過大。"""
    # shortcut: 權重含少數不計決標率的公告（全庫 13 筆），API 提供全區間平均時改用
    rows = [r for r in trend_months if r.get("avg_award_rate") is not None]
    weight = sum(int(r.get("award_count") or 0) for r in rows)
    if not weight:
        return None
    return sum(float(r["avg_award_rate"]) * int(r.get("award_count") or 0) for r in rows) / weight


def _render_kpi_summary(trend_months: list[dict], tender_count: int, search_payload: dict) -> None:
    """Swiss 細線單條 KPI 帶：主數字僅決標總額（30px），其餘三項縮為 15px 附註左對齊。"""
    if trend_months:
        tender_cnt = tender_count
        award_total = sum(float(r.get("award_total") or 0) for r in trend_months)
        budget_total = sum(float(r.get("budget_total") or 0) for r in trend_months)
        avg_rate = _weighted_award_rate(trend_months)
    else:
        items = search_payload.get("items", [])
        tender_cnt = int(search_payload.get("total") or len(items))
        award_total = sum(float(it.get("award_amount") or 0) for it in items)
        budget_total = sum(float(it.get("budget_amount") or 0) for it in items)
        rates = [float(it["award_rate"]) for it in items if it.get("award_rate") is not None]
        avg_rate = sum(rates) / len(rates) if rates else None

    aw_num, aw_unit = _split_num_unit(format_ntd(award_total, compact=True))
    budget_str = format_ntd(budget_total, compact=True)
    rate_str = format_pct(avg_rate)

    st.markdown(
        f"""
        <section class="swiss-kpi" data-testid="kpi-strip" aria-label="核心採購指標">
            <div class="swiss-kpi-main">
                <div class="swiss-kpi-label">決標總額</div>
                <div class="swiss-kpi-num">{html.escape(aw_num)}<span class="swiss-kpi-unit">{html.escape(aw_unit)}</span></div>
            </div>
            <div class="swiss-kpi-notes">
                <div class="swiss-kpi-note">
                    <div class="swiss-note-k">標案件數（區間合計）</div>
                    <div class="swiss-note-v">{tender_cnt:,} 件</div>
                </div>
                <div class="swiss-kpi-note">
                    <div class="swiss-note-k">預算總額</div>
                    <div class="swiss-note-v">{html.escape(budget_str)}</div>
                </div>
                <div class="swiss-kpi-note">
                    <div class="swiss-note-k">平均決標率</div>
                    <div class="swiss-note-v">{html.escape(rate_str)}</div>
                </div>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_vendor_tab(client: TenderAPIClient, filters: FilterParams) -> None:
    """得標廠商分析分頁（Kelly · 5.4.4 圖表 #4 橫條＋上方完整廠名、#5 Airtable 比較表與明細）。"""
    # 01 — 圖表 #4（節標題 24px，廠商名放橫條正上方完整顯示）
    with st.container(border=True, key="panel_top_vendors"):
        h_left, h_right = st.columns([4.2, 1.25], vertical_alignment="center")
        with h_left:
            st.markdown(
                "<h2 class='section-heading'><span class='section-num'>01 —</span> 得標金額前 10 大廠商</h2>"
                "<p class='section-note'>已排除佔位統編 00000000；依得標總額排序，前 3 名以深灰藍階強調</p>",
                unsafe_allow_html=True,
            )
        with h_right:
            top_n = st.selectbox(
                "顯示家數",
                options=[3, 5, 10, 15, 20],
                index=2,
                format_func=lambda n: f"顯示前 {n} 名",
                label_visibility="collapsed",
                key="vendor_top_n",
            )
        vendors_top = client.get_vendors_top(filters, top=int(top_n))
        st.plotly_chart(build_top_vendors_chart(vendors_top), width="stretch", theme=None)

    # 02 — 圖表 #5（Airtable 單一比較表＋單一廠商歷次得標明細）
    with st.container(border=True, key="panel_vendor_compare"):
        st.markdown(
            "<h2 class='section-heading'><span class='section-num'>02 —</span> 廠商比較與商工摘要</h2>"
            "<p class='section-note'>選擇 1 至 5 家廠商，於同一張表格一次對照統一編號、資本額、得標件數、得標總額與平均決標率</p>",
            unsafe_allow_html=True,
        )

        if not vendors_top:
            st.info("目前篩選條件下查無得標廠商資料，請放寬左側篩選條件。")
            return

        vendor_label_map = {str(v["tax_id"]): f"{v['name']}（{v['tax_id']}）" for v in vendors_top}
        all_tax_ids = list(vendor_label_map.keys())
        default_compare = all_tax_ids[: min(3, len(all_tax_ids))]

        selected_tax_ids = st.multiselect(
            "選擇比較廠商（最多 5 家）",
            options=all_tax_ids,
            default=default_compare,
            max_selections=5,
            format_func=lambda tid: vendor_label_map.get(tid, tid),
            key="vendor_compare_ids",
        )

        compared = client.compare_vendors(filters, selected_tax_ids) if selected_tax_ids else []
        st.markdown(render_vendor_compare_airtable_html(compared), unsafe_allow_html=True)

        with st.expander("檢視單一廠商歷次得標明細", expanded=False):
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
                    d1.metric("統一編號", detail.get("tax_id", "—"))
                    d2.metric("商工狀態", detail.get("company_status") or STATUS_NOT_FOUND)
                    d3.metric("資本額", format_ntd(detail.get("capital_amount"), compact=True))
                    d4.metric("得標總額", format_ntd(detail.get("award_total"), compact=True))
                    awards_df = build_vendor_awards_table(detail)
                    if awards_df.empty:
                        st.info("此廠商於目前篩選條件下無明細案件。")
                    else:
                        st.dataframe(awards_df, width="stretch", hide_index=True)
                except APIError as exc:
                    st.warning(str(exc))


def _render_trend_tab(client: TenderAPIClient, filters: FilterParams) -> None:
    """採購趨勢分析分頁（Tim · 5.4.3 圖表 #1、#6）。"""
    trend_months = client.get_trend(filters, granularity="month", group_by="none")
    with st.container(border=True, key="panel_trend_monthly"):
        st.markdown(
            "<h2 class='section-heading'><span class='section-num'>01 —</span> 每月標案件數與預算總額趨勢</h2>",
            unsafe_allow_html=True,
        )
        st.plotly_chart(build_monthly_trend_chart(trend_months), width="stretch", theme=None)

    with st.container(border=True, key="panel_trend_rate"):
        st.markdown(
            "<h2 class='section-heading'><span class='section-num'>02 —</span> 平均決標率趨勢</h2>",
            unsafe_allow_html=True,
        )
        gran = st.radio(
            "平均決標率時間粒度",
            options=["quarter", "month", "year"],
            horizontal=True,
            format_func=lambda g: {"quarter": "按季", "month": "按月", "year": "按年"}[g],
            key="trend_rate_granularity",
        )
        trend_rate = client.get_trend(filters, granularity=gran, group_by="none")
        st.plotly_chart(build_award_rate_trend_chart(trend_rate), width="stretch", theme=None)


def _render_search_tab(client: TenderAPIClient, filters: FilterParams) -> None:
    """機關、類別與標案搜尋分頁（Mars · 5.4.2 圖表 #2、#3、#7）。"""
    c_left, c_right = st.columns(2)
    with c_left:
        with st.container(border=True, key="panel_agencies"), _api_guard():
            st.markdown(
                "<h2 class='section-heading'><span class='section-num'>01 —</span> 採購金額前 10 大機關</h2>",
                unsafe_allow_html=True,
            )
            top_agencies = client.get_trend(filters, group_by="agency", top=10)
            st.plotly_chart(build_top_agencies_chart(top_agencies), width="stretch", theme=None)
    with c_right:
        with st.container(border=True, key="panel_category"), _api_guard():
            st.markdown(
                "<h2 class='section-heading'><span class='section-num'>02 —</span> 標案類別占比</h2>",
                unsafe_allow_html=True,
            )
            cat_rows = client.get_trend(filters, group_by="category", top=10)
            st.plotly_chart(build_category_share_chart(cat_rows), width="stretch", theme=None)

    with st.container(border=True, key="panel_search"), _api_guard():
        h1, h2, h3 = st.columns([3.0, 1.4, 1.4], vertical_alignment="bottom")
        with h1:
            st.markdown(
                "<h2 class='section-heading'><span class='section-num'>03 —</span> 標案搜尋結果</h2>"
                "<p class='section-note'>依左側篩選條件即時更新，可切換排序欄位與方向</p>",
                unsafe_allow_html=True,
            )
        with h2:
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
        with h3:
            order_by = st.selectbox(
                "排序方向",
                options=["desc", "asc"],
                format_func=lambda x: "由大到小" if x == "desc" else "由小到大",
                key="search_order_by",
            )

        payload = client.search_tenders(filters, sort=sort_by, order=order_by, page=1, page_size=50)
        df = build_search_results_table(payload)
        st.caption(f"符合條件共 {payload.get('total', len(df)):,} 筆（本頁顯示 {len(df)} 筆）")
        if df.empty:
            st.info("目前篩選條件下無符合標案。")
        else:
            st.dataframe(
                df,
                width="stretch",
                hide_index=True,
                column_config={
                    # 值已是百分比（93.4），不可用 format="percent"
                    "決標率（%）": st.column_config.NumberColumn(format="%.1f%%"),
                    "預算金額": st.column_config.NumberColumn(format="localized"),
                    "決標金額": st.column_config.NumberColumn(format="localized"),
                },
            )
            if "決標率（%）" in df.columns and (df["決標率（%）"] > 100).any():
                st.caption("決標率超過 100% 表示決標金額高於預算，經核對為公告原文，可能為機關登錄錯誤，資料保留原值。")


def main() -> None:
    st.set_page_config(
        page_title="政府資訊採購分析",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _inject_styles()

    client, filters, health_info = _render_sidebar()

    is_api = client.mode == "api"
    dot_cls = "ok" if (is_api and health_info.get("status") == "ok") else ("err" if is_api else "")
    pill_txt = (
        f"即時 API · {health_info.get('database', 'ok')}"
        if is_api
        else "Mock 預覽資料"
    )
    st.markdown(
        f"""
        <div class="page-masthead">
            <div>
                <h1 class="page-title">政府資訊採購分析</h1>
                <div class="page-meta">
                    區間 <b>{filters.year_from}–{filters.year_to}</b>
                    &nbsp;·&nbsp; 機關 <b>{html.escape(filters.agency or '全部')}</b>
                    &nbsp;·&nbsp; 分類 <b>{html.escape(filters.category or '全部')}</b>
                    &nbsp;·&nbsp; 關鍵字 <b>{html.escape(filters.keyword or '無')}</b>
                </div>
            </div>
            <span class="source-tag"><span class="sb-dot {dot_cls}"></span>{html.escape(pill_txt)}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if health_info.get("status") != "ok":
        st.error(f"資料載入失敗：{health_info.get('detail', 'API 無法連線')}")
        st.info("若後端 FastAPI 尚未啟動，請開啟左側底部「資料來源與連線設定」切換至 Mock 假資料模式。")
        return

    with _api_guard():
        trend_months = client.get_trend(filters, granularity="month", group_by="none")
        search_payload = {} if trend_months else client.search_tenders(filters, page=1, page_size=50)
        tender_count = client.get_tender_count(filters) if trend_months else 0
        _render_kpi_summary(trend_months, tender_count, search_payload)

    tab_vendor, tab_trend, tab_search = st.tabs(
        [
            "得標廠商分析",
            "採購趨勢分析",
            "機關、類別與標案搜尋",
        ]
    )

    with tab_vendor, _api_guard():
        _render_vendor_tab(client, filters)
    with tab_trend, _api_guard():
        _render_trend_tab(client, filters)
    with tab_search:
        _render_search_tab(client, filters)


if __name__ == "__main__":
    main()

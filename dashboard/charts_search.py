"""標案搜尋與機關／類別分析圖表模組 — WBS 5.4.2（#57，負責人：Mars）。

說明：
- 本檔案由框架（5.4.1）先提供對齊 API 契約與 Mock JSON 的基本可出圖雛形，
  方便 Mars 開發 WBS 5.4.2（圖表 #2、#3、#7）時直接在此檔迭代優化，不與其他組員衝突。
- 對應 SD 第 11 節：
  - 圖表 #2：採購金額前 10 大機關（橫向長條，`/tender/trend?group_by=agency&top=10`）
  - 圖表 #3：標案類別占比（圓環圖，`/tender/trend?group_by=category`）
  - 圖表 #7：標案搜尋結果（可排序表格，`/tender/search`）
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go

from dashboard.charts import (
    PALETTE,
    SERIES_COLORS,
    apply_chart_theme,
    format_ntd,
    format_pct,
    make_empty_figure,
    safe_records,
)


def build_top_agencies_chart(rows: list[dict[str, Any]]) -> go.Figure:
    """圖表 #2：採購金額前 10 大機關（橫向長條圖）。"""
    data = safe_records(rows)
    if not data:
        return make_empty_figure("圖表 #2｜採購金額前 10 大機關")

    data = sorted(data, key=lambda r: float(r.get("award_total") or 0))
    names = [str(r.get("group") or r.get("group_code")) for r in data]
    totals_m = [float(r.get("award_total") or 0) / 1e6 for r in data]
    labels = [format_ntd(r.get("award_total"), compact=True) for r in data]
    hover = [
        f"<b>{r.get('group')}</b>（代碼：{r.get('group_code')}）<br>"
        f"決標總額：{format_ntd(r.get('award_total'), compact=False)}<br>"
        f"預算總額：{format_ntd(r.get('budget_total'), compact=False)}<br>"
        f"件數：{r.get('award_count', 0):,} / {r.get('tender_count', 0):,} 件｜平均決標率：{format_pct(r.get('avg_award_rate'))}"
        for r in data
    ]

    fig = go.Figure(
        go.Bar(
            x=totals_m,
            y=names,
            orientation="h",
            marker=dict(color=PALETTE["accent"], cornerradius=5),
            text=labels,
            textposition="outside",
            cliponaxis=False,
            hovertext=hover,
            hoverinfo="text",
        )
    )
    fig.update_xaxes(title_text="決標總額（百萬元）", showgrid=True, gridcolor=PALETTE["grid"])
    fig.update_yaxes(showgrid=False, automargin=True)
    return apply_chart_theme(
        fig,
        title="圖表 #2｜採購金額前 10 大機關",
        height=max(320, 48 * len(data) + 110),
        show_legend=False,
        margin=dict(l=16, r=90, t=48, b=42),
    )


def build_category_share_chart(rows: list[dict[str, Any]]) -> go.Figure:
    """圖表 #3：標案類別占比（圓環圖）。"""
    data = safe_records(rows)
    if not data:
        return make_empty_figure("圖表 #3｜標案類別占比")

    labels = [f"{r.get('group_code', '')} {r.get('group', '')}".strip() for r in data]
    values = [float(r.get("award_total") or r.get("tender_count") or 0) for r in data]

    fig = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            hole=0.52,
            marker=dict(colors=SERIES_COLORS[: len(data)]),
            textinfo="label+percent",
            hovertemplate="<b>%{label}</b><br>金額：NT$ %{value:,.0f}<br>占比：%{percent}<extra></extra>",
        )
    )
    return apply_chart_theme(
        fig,
        title="圖表 #3｜標案類別占比（依決標總額）",
        height=360,
        show_legend=True,
        margin=dict(l=16, r=16, t=48, b=24),
    )


def build_search_results_table(search_payload: dict[str, Any] | None) -> pd.DataFrame:
    """圖表 #7：標案搜尋結果可排序表格（/tender/search）。"""
    items = safe_records((search_payload or {}).get("items"))
    records = []
    for it in items:
        vendors = "、".join(
            f"{v.get('name')} ({v.get('tax_id')})"
            for v in (it.get("vendors") or [])
            if v.get("name")
        ) or "—"
        records.append(
            {
                "標案識別碼": it.get("tender_id") or "—",
                "招標機關": it.get("agency_name") or "—",
                "標案名稱": it.get("title") or "—",
                "分類": f"{it.get('category', '')} {it.get('category_name', '')}".strip() or "—",
                "公告日期": it.get("announce_date") or "—",
                "決標日期": it.get("award_date") or "—",
                "預算金額": it.get("budget_amount"),
                "決標金額": it.get("award_amount"),
                "決標率": format_pct(it.get("award_rate")),
                "得標廠商": vendors,
            }
        )
    return pd.DataFrame(records)

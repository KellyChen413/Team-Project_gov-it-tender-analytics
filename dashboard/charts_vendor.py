"""得標廠商分析圖表模組 — WBS 5.4.4（#59，負責人：Kelly）。

對應 SD 第 11 節：
- 圖表 #4：得標金額前 10 大廠商（橫向長條，`/tender/vendor?top=10`）
- 圖表 #5：廠商比較（件數、金額、平均決標率，`/tender/vendor?tax_ids=...`）
- 附帶：單一廠商明細表格（`/tender/vendor?tax_id=...`）
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from dashboard.charts import (
    PALETTE,
    SERIES_COLORS,
    apply_chart_theme,
    format_ntd,
    format_pct,
    make_empty_figure,
    safe_records,
)


def build_top_vendors_chart(vendors: list[dict[str, Any]]) -> go.Figure:
    """圖表 #4：得標金額前 10 大廠商（橫向長條圖）。"""
    rows = [r for r in safe_records(vendors) if r.get("tax_id") != "00000000"]
    if not rows:
        return make_empty_figure("圖表 #4｜得標金額前 10 大廠商")

    rows = sorted(rows, key=lambda r: float(r.get("award_total") or 0))
    names = [str(r.get("name") or r.get("tax_id")) for r in rows]
    totals_m = [float(r.get("award_total") or 0) / 1e6 for r in rows]
    labels = [format_ntd(r.get("award_total"), compact=True) for r in rows]

    hover_texts = []
    for r in rows:
        top_ag = (r.get("top_agencies") or [{}])[0].get("agency_name") or "—"
        status = r.get("company_status") or "非公司型態／查無"
        cap = format_ntd(r.get("capital_amount"), compact=True)
        hover_texts.append(
            f"<b>{r.get('name')}</b>（統編：{r.get('tax_id')}）<br>"
            f"得標總額：{format_ntd(r.get('award_total'), compact=False)}<br>"
            f"得標件數：{r.get('award_count', 0):,} 件｜平均決標率：{format_pct(r.get('avg_award_rate'))}<br>"
            f"商工狀態：{status}｜資本額：{cap}<br>"
            f"主力服務機關：{top_ag}"
        )

    fig = go.Figure(
        go.Bar(
            x=totals_m,
            y=names,
            orientation="h",
            marker=dict(color=PALETTE["primary"], cornerradius=5),
            text=labels,
            textposition="outside",
            cliponaxis=False,
            hovertext=hover_texts,
            hoverinfo="text",
            name="得標總額",
        )
    )
    fig.update_xaxes(title_text="得標總額（百萬元）", showgrid=True, gridcolor=PALETTE["grid"])
    fig.update_yaxes(showgrid=False, automargin=True)
    height = max(320, 48 * len(rows) + 110)
    return apply_chart_theme(
        fig,
        title="圖表 #4｜得標金額前 10 大廠商",
        height=height,
        show_legend=False,
        margin=dict(l=16, r=90, t=48, b=42),
    )


def build_vendor_compare_chart(vendors: list[dict[str, Any]]) -> go.Figure:
    """圖表 #5：多廠商比較分組長條圖（得標總額、得標件數、平均決標率三指標並列）。"""
    rows = safe_records(vendors)
    if not rows:
        return make_empty_figure("圖表 #5｜廠商比較（件數、金額、平均決標率）", "請於上方選擇 1–5 家廠商進行比較")

    names = [str(r.get("name") or r.get("tax_id")) for r in rows]
    short_names = [n if len(n) <= 10 else f"{n[:9]}…" for n in names]
    amounts_m = [float(r.get("award_total") or 0) / 1e6 for r in rows]
    counts = [int(r.get("award_count") or 0) for r in rows]
    rates_pct = [
        round(float(r["avg_award_rate"]) * 100, 1) if r.get("avg_award_rate") is not None else 0.0
        for r in rows
    ]

    fig = make_subplots(
        rows=1,
        cols=3,
        subplot_titles=("得標總額（百萬元）", "得標件數（件）", "平均決標率（%）"),
        horizontal_spacing=0.10,
    )

    colors = [SERIES_COLORS[i % len(SERIES_COLORS)] for i in range(len(rows))]

    fig.add_trace(
        go.Bar(
            x=short_names,
            y=amounts_m,
            marker=dict(color=colors, cornerradius=4),
            text=[format_ntd(r.get("award_total"), compact=True) for r in rows],
            textposition="outside",
            cliponaxis=False,
            customdata=names,
            hovertemplate="<b>%{customdata}</b><br>得標總額：%{y:,.1f} 百萬元<extra></extra>",
            showlegend=False,
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Bar(
            x=short_names,
            y=counts,
            marker=dict(color=colors, cornerradius=4),
            text=[f"{c} 件" for c in counts],
            textposition="outside",
            cliponaxis=False,
            customdata=names,
            hovertemplate="<b>%{customdata}</b><br>得標件數：%{y:,} 件<extra></extra>",
            showlegend=False,
        ),
        row=1,
        col=2,
    )
    fig.add_trace(
        go.Bar(
            x=short_names,
            y=rates_pct,
            marker=dict(color=colors, cornerradius=4),
            text=[format_pct(r.get("avg_award_rate")) for r in rows],
            textposition="outside",
            cliponaxis=False,
            customdata=names,
            hovertemplate="<b>%{customdata}</b><br>平均決標率：%{y:.1f}%<extra></extra>",
            showlegend=False,
        ),
        row=1,
        col=3,
    )

    fig.update_yaxes(range=[0, max(rates_pct + [100]) * 1.15], row=1, col=3)
    return apply_chart_theme(
        fig,
        title="圖表 #5｜廠商多維度比較（金額・件數・平均決標率）",
        height=390,
        show_legend=False,
        margin=dict(l=16, r=16, t=68, b=46),
    )


def build_vendor_compare_table(vendors: list[dict[str, Any]]) -> pd.DataFrame:
    """整理比較廠商之商工與得標摘要表。"""
    records = []
    for r in safe_records(vendors):
        top_ag = "、".join(
            f"{a.get('agency_name')}（{a.get('award_count')}件）"
            for a in (r.get("top_agencies") or [])[:3]
            if a.get("agency_name")
        ) or "—"
        records.append(
            {
                "統編": r.get("tax_id", "—"),
                "廠商名稱": r.get("name", "—"),
                "商工狀態": r.get("company_status") or "非公司型態／查無",
                "資本額": format_ntd(r.get("capital_amount"), compact=True),
                "得標件數": int(r.get("award_count") or 0),
                "得標總額": format_ntd(r.get("award_total"), compact=True),
                "平均決標率": format_pct(r.get("avg_award_rate")),
                "主力服務機關": top_ag,
            }
        )
    return pd.DataFrame(records)


def build_vendor_awards_table(detail: dict[str, Any] | None) -> pd.DataFrame:
    """整理單一廠商明細模式（/tender/vendor?tax_id=...）的得標案件表。"""
    if not detail:
        return pd.DataFrame()
    records = []
    for aw in safe_records(detail.get("awards")):
        records.append(
            {
                "標案編號": aw.get("tender_id") or aw.get("case_no") or "—",
                "標案名稱": aw.get("title") or "—",
                "招標機關": aw.get("agency_name") or "—",
                "決標日期": aw.get("award_date") or "—",
                "決標金額": format_ntd(aw.get("award_amount"), compact=False),
            }
        )
    return pd.DataFrame(records)

"""採購趨勢分析圖表模組 — WBS 5.4.3（#58，負責人：Tim）。

說明：
- 本檔案由框架（5.4.1）先提供對齊 API 契約與 Mock JSON 的基本可出圖雛形，
  方便 Tim 開發 WBS 5.4.3（圖表 #1、#6）時直接在此檔迭代優化，不與其他組員衝突。
- 對應 SD 第 11 節：
  - 圖表 #1：每月標案件數與預算總額趨勢（長條＋折線雙軸，`/tender/trend?granularity=month`）
  - 圖表 #6：平均決標率趨勢（折線，`/tender/trend?granularity=quarter`）
"""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from dashboard.charts import (
    PALETTE,
    apply_chart_theme,
    format_ntd,
    make_empty_figure,
    safe_records,
)


def build_monthly_trend_chart(rows: list[dict[str, Any]]) -> go.Figure:
    """圖表 #1：每月標案件數與預算總額趨勢（長條＋折線雙軸）。"""
    data = safe_records(rows)
    if not data:
        return make_empty_figure("圖表 #1｜每月標案件數與預算總額趨勢")

    periods = [str(r.get("period") or "") for r in data]
    counts = [int(r.get("tender_count") or 0) for r in data]
    budgets_m = [float(r.get("budget_total") or 0) / 1e8 for r in data]
    awards_m = [float(r.get("award_total") or 0) / 1e8 for r in data]

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(
            x=periods,
            y=counts,
            name="標案件數（件）",
            marker=dict(color="#bfdbfe", line=dict(color=PALETTE["primary"], width=1.2), cornerradius=4),
            hovertemplate="期間：%{x}<br>標案件數：%{y:,} 件<extra></extra>",
        ),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(
            x=periods,
            y=budgets_m,
            name="預算總額（億元）",
            mode="lines+markers",
            line=dict(color=PALETTE["primary"], width=2.6),
            marker=dict(size=7),
            customdata=[format_ntd(r.get("budget_total"), compact=True) for r in data],
            hovertemplate="期間：%{x}<br>預算總額：%{customdata}<extra></extra>",
        ),
        secondary_y=True,
    )
    fig.add_trace(
        go.Scatter(
            x=periods,
            y=awards_m,
            name="決標總額（億元）",
            mode="lines+markers",
            line=dict(color=PALETTE["success"], width=2.2, dash="dot"),
            marker=dict(size=6),
            customdata=[format_ntd(r.get("award_total"), compact=True) for r in data],
            hovertemplate="期間：%{x}<br>決標總額：%{customdata}<extra></extra>",
        ),
        secondary_y=True,
    )

    fig.update_yaxes(title_text="標案件數（件）", secondary_y=False, gridcolor=PALETTE["grid"])
    fig.update_yaxes(title_text="金額（億元）", secondary_y=True, showgrid=False)
    return apply_chart_theme(
        fig,
        title="圖表 #1｜每月標案件數與預算／決標總額趨勢",
        height=370,
        show_legend=True,
    )


def build_award_rate_trend_chart(rows: list[dict[str, Any]]) -> go.Figure:
    """圖表 #6：平均決標率趨勢（折線圖，支援季／月粒度）。"""
    data = safe_records(rows)
    if not data:
        return make_empty_figure("圖表 #6｜平均決標率趨勢")

    periods = [str(r.get("period") or "") for r in data]
    rates = [
        round(float(r["avg_award_rate"]) * 100, 1) if r.get("avg_award_rate") is not None else None
        for r in data
    ]

    fig = go.Figure(
        go.Scatter(
            x=periods,
            y=rates,
            mode="lines+markers+text",
            name="平均決標率",
            line=dict(color=PALETTE["success"], width=2.8),
            marker=dict(size=8, color=PALETTE["success"], line=dict(color="#ffffff", width=1.5)),
            text=[f"{v:.1f}%" if v is not None else "" for v in rates],
            textposition="top center",
            hovertemplate="期間：%{x}<br>平均決標率：%{y:.1f}%<extra></extra>",
        )
    )
    valid = [v for v in rates if v is not None]
    y_min = max(0, min(valid) - 10) if valid else 0
    y_max = min(105, max(valid) + 6) if valid else 100
    fig.update_yaxes(title_text="平均決標率（%）", range=[y_min, y_max])
    return apply_chart_theme(
        fig,
        title="圖表 #6｜平均決標率趨勢",
        height=350,
        show_legend=False,
    )

"""採購趨勢分析圖表模組 — WBS 5.4.3（#58，負責人：Tim）。

說明：
- 對應 SD 第 11 節與 `docs/api_contract.md` 第 3 節（`GET /tender/trend`）：
  - 圖表 #1：每月標案件數與預算／決標總額趨勢（長條＋折線雙軸，`/tender/trend?granularity=month`）
  - 圖表 #6：平均決標率趨勢（折線＋區間平均參考線，支援季／月／年粒度）
- 針對 2024–2026 真實 36 個月資料優化：自動依 `period` 排序、多點自動隱藏資料標籤防重疊、
  統一 X 軸 hover、高峰標註與全空／部分空值安全處理。
"""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from dashboard.charts import (
    PALETTE,
    apply_chart_theme,
    format_ntd,
    format_pct,
    make_empty_figure,
    safe_records,
)

# 超過此點數時（例如 36 個月）自動隱藏折線上的文字標籤，避免重疊
_MAX_INLINE_LABEL_POINTS = 14


def _sort_by_period(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """依 period 字串由舊到新排序（YYYY-MM / YYYY-Q# / YYYY 皆符合字典序）。"""
    return sorted(rows, key=lambda r: str(r.get("period") or ""))


def _to_yi(value: Any) -> float | None:
    """將新台幣元轉為「億元」；無值時回傳 None 以保留折線斷點。"""
    if value is None:
        return None
    try:
        return float(value) / 1e8
    except (TypeError, ValueError):
        return None


def build_monthly_trend_chart(rows: list[dict[str, Any]]) -> go.Figure:
    """圖表 #1：每月標案件數與預算／決標總額趨勢（長條＋折線雙軸）。"""
    data = _sort_by_period(safe_records(rows))
    if not data:
        return make_empty_figure("圖表 #1｜每月標案件數與預算／決標總額趨勢")

    periods = [str(r.get("period") or "") for r in data]
    counts = [int(r.get("tender_count") or 0) for r in data]
    budgets_yi = [_to_yi(r.get("budget_total")) for r in data]
    awards_yi = [_to_yi(r.get("award_total")) for r in data]

    bar_custom = [
        [
            int(r.get("award_count") or 0),
            format_pct(r.get("avg_award_rate")),
        ]
        for r in data
    ]
    budget_labels = [format_ntd(r.get("budget_total"), compact=True) for r in data]
    award_labels = [format_ntd(r.get("award_total"), compact=True) for r in data]

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(
            x=periods,
            y=counts,
            name="標案件數（件）",
            marker=dict(
                color="#bfdbfe",
                line=dict(color=PALETTE["primary"], width=1.0),
                cornerradius=4,
            ),
            customdata=bar_custom,
            hovertemplate=(
                "標案件數：%{y:,} 件"
                "<br>決標公告數：%{customdata[0]:,} 則"
                "<br>平均決標率：%{customdata[1]}<extra></extra>"
            ),
        ),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(
            x=periods,
            y=budgets_yi,
            name="預算總額（億元）",
            mode="lines+markers",
            connectgaps=False,
            line=dict(color=PALETTE["primary"], width=2.4),
            marker=dict(size=6),
            customdata=budget_labels,
            hovertemplate="預算總額：%{customdata}<extra></extra>",
        ),
        secondary_y=True,
    )
    fig.add_trace(
        go.Scatter(
            x=periods,
            y=awards_yi,
            name="決標總額（億元）",
            mode="lines+markers",
            connectgaps=False,
            line=dict(color=PALETTE["success"], width=2.2, dash="dot"),
            marker=dict(size=5.5),
            customdata=award_labels,
            hovertemplate="決標總額：%{customdata}<extra></extra>",
        ),
        secondary_y=True,
    )

    # 資料超過 1 期時，標註決標總額最高峰月份
    valid_awards = [(idx, val) for idx, val in enumerate(awards_yi) if val is not None]
    if len(valid_awards) > 1:
        peak_idx, peak_val = max(valid_awards, key=lambda item: item[1])
        fig.add_annotation(
            x=periods[peak_idx],
            y=peak_val,
            yref="y2",
            text=f"高峰 {award_labels[peak_idx]}",
            showarrow=True,
            arrowhead=2,
            arrowsize=0.8,
            arrowcolor=PALETTE["success"],
            ax=0,
            ay=-28,
            font=dict(size=11, color=PALETTE["success"]),
            bgcolor="rgba(255,255,255,0.88)",
            bordercolor=PALETTE["success"],
            borderwidth=1,
            borderpad=3,
        )

    fig.update_xaxes(
        type="category",
        tickangle=-35 if len(periods) > 8 else 0,
        nticks=min(len(periods), 18),
    )
    fig.update_yaxes(
        title_text="標案件數（件）",
        secondary_y=False,
        gridcolor=PALETTE["grid"],
        rangemode="tozero",
    )
    fig.update_yaxes(
        title_text="金額（億元）",
        secondary_y=True,
        showgrid=False,
        rangemode="tozero",
    )
    fig.update_layout(hovermode="x unified")
    return apply_chart_theme(
        fig,
        title="圖表 #1｜每月標案件數與預算／決標總額趨勢",
        height=390,
        show_legend=True,
    )


def build_award_rate_trend_chart(rows: list[dict[str, Any]]) -> go.Figure:
    """圖表 #6：平均決標率趨勢（折線圖＋區間平均線，支援季／月／年粒度）。"""
    data = _sort_by_period(safe_records(rows))
    if not data:
        return make_empty_figure("圖表 #6｜平均決標率趨勢")

    periods = [str(r.get("period") or "") for r in data]
    rates = [
        round(float(r["avg_award_rate"]) * 100, 1)
        if r.get("avg_award_rate") is not None
        else None
        for r in data
    ]
    valid = [v for v in rates if v is not None]
    if not valid:
        return make_empty_figure("圖表 #6｜平均決標率趨勢", message="此篩選區間查無有效決標率資料")

    show_text = len(periods) <= _MAX_INLINE_LABEL_POINTS
    custom_hover = [
        [
            int(r.get("award_count") or 0),
            format_ntd(r.get("award_total"), compact=True),
        ]
        for r in data
    ]

    fig = go.Figure(
        go.Scatter(
            x=periods,
            y=rates,
            mode="lines+markers+text" if show_text else "lines+markers",
            name="平均決標率",
            connectgaps=False,
            line=dict(color=PALETTE["success"], width=2.6),
            marker=dict(
                size=7.5 if show_text else 5.5,
                color=PALETTE["success"],
                line=dict(color="#ffffff", width=1.4),
            ),
            text=[f"{v:.1f}%" if v is not None else "" for v in rates] if show_text else None,
            textposition="top center",
            customdata=custom_hover,
            hovertemplate=(
                "期間：%{x}"
                "<br>平均決標率：%{y:.1f}%"
                "<br>決標公告數：%{customdata[0]:,} 則"
                "<br>決標總額：%{customdata[1]}<extra></extra>"
            ),
        )
    )

    mean_rate = sum(valid) / len(valid)
    fig.add_hline(
        y=mean_rate,
        line_dash="dash",
        line_color=PALETTE["muted"],
        line_width=1.4,
        annotation_text=f"區間平均 {mean_rate:.1f}%",
        annotation_position="top right",
        annotation_font=dict(size=11, color=PALETTE["muted"]),
    )

    y_min = max(0.0, min(valid) - 8.0)
    y_max = min(105.0, max(valid) + 6.0)
    fig.update_xaxes(
        type="category",
        tickangle=-35 if len(periods) > 8 else 0,
        nticks=min(len(periods), 18),
    )
    fig.update_yaxes(title_text="平均決標率（%）", range=[y_min, y_max], ticksuffix="%")
    return apply_chart_theme(
        fig,
        title="圖表 #6｜平均決標率趨勢",
        height=360,
        show_legend=False,
    )

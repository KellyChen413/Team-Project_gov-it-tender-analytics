"""Dashboard 共用 Plotly 樣式、色盤與格式化工具（WBS 5.4.1，Kelly 維護）。

全組 7 張圖表統一引用本模組的色盤與 ``apply_chart_theme``，確保視覺風格一致：
- 圖表 #1、#6：``dashboard/charts_trend.py``（Tim，5.4.3 #58）
- 圖表 #2、#3、#7：``dashboard/charts_search.py``（Mars，5.4.2 #57）
- 圖表 #4、#5：``dashboard/charts_vendor.py``（Kelly，5.4.4 #59）
"""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

# 全站統一色盤
PALETTE = {
    "navy": "#1e293b",
    "primary": "#2563eb",
    "secondary": "#0ea5e9",
    "accent": "#ea580c",
    "success": "#16a34a",
    "warning": "#d97706",
    "danger": "#dc2626",
    "muted": "#64748b",
    "grid": "#e2e8f0",
    "bg": "#ffffff",
}

SERIES_COLORS = [
    "#2563eb",
    "#ea580c",
    "#16a34a",
    "#7c3aed",
    "#0891b2",
    "#d97706",
    "#db2777",
    "#475569",
]

FONT_FAMILY = "Microsoft JhengHei, PingFang TC, Noto Sans TC, sans-serif"


def format_ntd(amount: float | int | None, *, compact: bool = True) -> str:
    """格式化新台幣金額（支援億／萬簡寫或千分位全稱）。"""
    if amount is None:
        return "—"
    val = float(amount)
    if compact:
        abs_v = abs(val)
        if abs_v >= 1e8:
            return f"{val / 1e8:,.2f} 億元"
        if abs_v >= 1e4:
            return f"{val / 1e4:,.0f} 萬元"
    return f"NT$ {val:,.0f}"


def format_pct(rate: float | None, *, digits: int = 1) -> str:
    """將 0~1 比例格式化為百分比字串（如 0.934 -> 93.4%）。"""
    if rate is None:
        return "—"
    return f"{float(rate) * 100:.{digits}f}%"


def apply_chart_theme(
    fig: go.Figure,
    *,
    title: str = "",
    height: int = 380,
    show_legend: bool = True,
    margin: dict[str, int] | None = None,
) -> go.Figure:
    """套用全組一致的 Plotly 圖表外觀。"""
    fig.update_layout(
        title=dict(
            text=title,
            font=dict(size=15, color=PALETTE["navy"], family=FONT_FAMILY),
            x=0.0,
            xanchor="left",
        )
        if title
        else None,
        height=height,
        font=dict(family=FONT_FAMILY, size=12, color=PALETTE["navy"]),
        paper_bgcolor=PALETTE["bg"],
        plot_bgcolor=PALETTE["bg"],
        showlegend=show_legend,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            font=dict(size=11),
        ),
        margin=margin or dict(l=16, r=20, t=48 if title else 24, b=36),
        hoverlabel=dict(bgcolor="#0f172a", font_color="#ffffff", font_family=FONT_FAMILY),
    )
    fig.update_xaxes(showgrid=False, linecolor=PALETTE["grid"], tickfont=dict(color=PALETTE["muted"]))
    fig.update_yaxes(gridcolor=PALETTE["grid"], zerolinecolor=PALETTE["grid"], tickfont=dict(color=PALETTE["muted"]))
    return fig


def make_empty_figure(title: str, message: str = "目前篩選條件下無符合資料") -> go.Figure:
    """無資料時的統一佔位圖表，避免前端報錯或顯示空白框。"""
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.5,
        showarrow=False,
        font=dict(size=13, color=PALETTE["muted"], family=FONT_FAMILY),
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return apply_chart_theme(fig, title=title, height=320, show_legend=False)


def safe_records(rows: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """防呆轉換：確保資料為 list[dict]。"""
    return [r for r in (rows or []) if isinstance(r, dict)]

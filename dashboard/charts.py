"""Dashboard 共用 Plotly 樣式、色盤與格式化工具（WBS 5.4.1，Kelly 維護）。

定稿風格：B 深灰藍霧灰 × Swiss 細線排版（Operate 模式）：
- 主色 `#232A3A`、底色 `#EEF1F5`、次色 `#6B7F9E` / `#A8B4C4`，全站單一冷灰藍系統，
  無亮藍、無漸層、無玻璃擬態、無 emoji、無彩虹色。
- 全組 7 張圖表統一引用本模組之色盤與 ``apply_chart_theme``，Mars／Tim 的圖表模組不需改碼即可同步套用一致風格：
  - 圖表 #1、#6：``dashboard/charts_trend.py``（Tim，5.4.3 #58）
  - 圖表 #2、#3、#7：``dashboard/charts_search.py``（Mars，5.4.2 #57）
  - 圖表 #4、#5：``dashboard/charts_vendor.py``（Kelly，5.4.4 #59）
"""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

# 定稿色盤：B 深灰藍霧灰（#232A3A / #6B7F9E / #A8B4C4 / #EEF1F5 / #FFFFFF）
PALETTE = {
    "navy": "#232A3A",         # 主文字／深灰藍主色
    "primary": "#232A3A",      # 唯一主色：深灰藍
    "primary_mid": "#6B7F9E",  # 次色：霧灰藍
    "primary_soft": "#899BB4", # 中介霧灰藍（第 3 名）
    "neutral_bar": "#A8B4C4",  # 第 4 名以後弱化次色
    "secondary": "#6B7F9E",    # 輔助線條色
    "accent": "#232A3A",       # 同步 Mars 機關排行長條至深灰藍
    "success": "#6B7F9E",      # 同步 Tim 趨勢折線至霧灰藍
    "warning": "#6B7F9E",      # 霧灰藍狀態點（維持全站單色系）
    "danger": "#232A3A",       # 深灰藍強調（不引入刺眼紅）
    "muted": "#6B7F9E",        # 座標軸與附註文字
    "grid": "#DCE2EB",         # Swiss 極細格線
    "bg": "#FFFFFF",           # 圖表純白畫布
    "canvas": "#EEF1F5",       # 頁面霧灰底色
}

# 單色系明度階梯（圖表 #3 圓環圖等共用，嚴格限縮於深灰藍霧灰系）
SERIES_COLORS = [
    "#232A3A",
    "#45526B",
    "#6B7F9E",
    "#899BB4",
    "#A8B4C4",
    "#C2CCD9",
    "#556580",
    "#7A8DA9",
]

FONT_FAMILY = "Inter, Noto Sans TC, Microsoft JhengHei, PingFang TC, sans-serif"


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
    height: int = 360,
    show_legend: bool = True,
    margin: dict[str, int] | None = None,
) -> go.Figure:
    """套用全組一致的 Swiss 細線 Operate 模式 Plotly 外觀。"""
    layout_kwargs: dict[str, Any] = dict(
        height=height,
        font=dict(family=FONT_FAMILY, size=15, color=PALETTE["navy"]),
        paper_bgcolor=PALETTE["bg"],
        plot_bgcolor=PALETTE["bg"],
        showlegend=show_legend,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            font=dict(size=15, color=PALETTE["muted"]),
            bgcolor="rgba(0,0,0,0)",
        ),
        margin=margin or dict(l=16, r=20, t=48 if title else 16, b=40),
        hoverlabel=dict(
            bgcolor="#232A3A",
            bordercolor="#232A3A",
            font=dict(color="#FFFFFF", family=FONT_FAMILY, size=15),
        ),
    )
    if title:
        layout_kwargs["title"] = dict(
            text=title,
            font=dict(size=20, color=PALETTE["navy"], family=FONT_FAMILY, weight=700),
            x=0.0,
            xanchor="left",
            pad=dict(b=8),
        )
    else:
        layout_kwargs["title"] = dict(text="")

    fig.update_layout(**layout_kwargs)
    fig.update_xaxes(
        showgrid=False,
        automargin=True,
        linecolor=PALETTE["grid"],
        linewidth=1,
        tickfont=dict(color=PALETTE["muted"], size=15),
        title_font=dict(color=PALETTE["muted"], size=15),
    )
    fig.update_yaxes(
        automargin=True,
        gridcolor=PALETTE["grid"],
        gridwidth=1,
        zerolinecolor=PALETTE["grid"],
        zerolinewidth=1,
        tickfont=dict(color=PALETTE["muted"], size=15),
        title_font=dict(color=PALETTE["muted"], size=15),
    )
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
        font=dict(size=16, color=PALETTE["muted"], family=FONT_FAMILY),
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return apply_chart_theme(fig, title=title, height=260, show_legend=False)


def safe_records(rows: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """防呆轉換：確保資料為 list[dict]。"""
    return [r for r in (rows or []) if isinstance(r, dict)]

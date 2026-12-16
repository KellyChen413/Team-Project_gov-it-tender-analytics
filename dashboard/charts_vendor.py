"""得標廠商分析圖表模組 — WBS 5.4.4（#59，負責人：Kelly）。

定稿風格：B 深灰藍霧灰 × Swiss 細線排版（Operate 模式）：
- 圖表 #4：得標金額前 10 大廠商（橫向長條；16px 完整廠商名置於橫條正上方，不截斷）
- 圖表 #5：廠商比較表（Airtable 結構化表格，一次對照廠商名、統編、資本額、件數、總額、決標率）
  ※ 保留 ``build_vendor_compare_chart`` 以相容既有單元測試與 API 介面。
- 附帶：比較 DataFrame 與單一廠商歷次得標明細表
"""

from __future__ import annotations

import html
from typing import Any

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from dashboard.charts import (
    FONT_FAMILY,
    PALETTE,
    SERIES_COLORS,
    apply_chart_theme,
    format_ntd,
    format_pct,
    make_empty_figure,
    safe_records,
)

# 查無原因不只非公司型態（分公司、大學、事務所也查無公司登記），故不寫明型態
STATUS_NOT_FOUND = "商工查無"

# 圖表 #4 排名色階（限縮於 #232A3A / #6B7F9E / #899BB4 / #A8B4C4）
_TOP3_COLORS = [
    PALETTE["primary"],       # #1 深灰藍 #232A3A
    PALETTE["primary_mid"],   # #2 霧灰藍 #6B7F9E
    PALETTE["primary_soft"],  # #3 淺霧灰藍 #899BB4
]


def _bar_color_for_rank(rank: int) -> str:
    if 1 <= rank <= len(_TOP3_COLORS):
        return _TOP3_COLORS[rank - 1]
    return PALETTE["neutral_bar"]


def build_top_vendors_chart(vendors: list[dict[str, Any]]) -> go.Figure:
    """圖表 #4：得標金額前 10 大廠商（橫向長條圖，16px 完整廠商名置於橫條正上方）。"""
    rows = [r for r in safe_records(vendors) if r.get("tax_id") != "00000000"]
    if not rows:
        return make_empty_figure("")

    # 由大到小排出正式名次 #1..#N；#1 放在最上方（y = n - 1）
    ranked = sorted(rows, key=lambda r: float(r.get("award_total") or 0), reverse=True)
    n = len(ranked)

    y_positions = [n - 1 - idx for idx in range(n)]
    x_values_m = [float(r.get("award_total") or 0) / 1e6 for r in ranked]
    bar_colors = [_bar_color_for_rank(idx + 1) for idx in range(n)]
    value_labels = [format_ntd(r.get("award_total"), compact=True) for r in ranked]
    value_colors = [PALETTE["primary"] if idx == 0 else PALETTE["primary_mid"] for idx in range(n)]
    hover_texts: list[str] = []
    annotations: list[dict[str, Any]] = []

    for idx, r in enumerate(ranked):
        rank = idx + 1
        y_pos = y_positions[idx]
        raw_name = str(r.get("name") or r.get("tax_id"))
        safe_name = html.escape(raw_name)
        top_ag = (r.get("top_agencies") or [{}])[0].get("agency_name") or "—"
        status = r.get("company_status") or STATUS_NOT_FOUND
        cap = format_ntd(r.get("capital_amount"), compact=True)
        count = int(r.get("award_count") or 0)
        rate_str = format_pct(r.get("avg_award_rate"))

        # 16px 完整廠商名稱放於橫條正上方（左對齊 x=0，絕不截斷）
        rank_color = PALETTE["primary"] if rank <= 3 else PALETTE["primary_mid"]
        name_color = PALETTE["primary"] if rank <= 3 else "#4A5870"
        annotations.append(
            dict(
                x=0,
                xref="x",
                xanchor="left",
                y=y_pos + 0.24,
                yref="y",
                yanchor="bottom",
                text=(
                    f"<span style='color:{rank_color};font-weight:700;'>#{rank:02d}</span>"
                    f"  <span style='color:{name_color};font-weight:600;'>{safe_name}</span>"
                    f"  <span style='color:{PALETTE['primary_mid']};font-size:15px;'>"
                    f"（{count} 件 · 決標率 {rate_str}）</span>"
                ),
                showarrow=False,
                align="left",
                font=dict(size=16, family=FONT_FAMILY, color=name_color),
            )
        )

        hover_texts.append(
            f"<b>#{rank} {safe_name}</b>（統編：{html.escape(str(r.get('tax_id') or '—'))}）<br>"
            f"得標總額：{format_ntd(r.get('award_total'), compact=False)}<br>"
            f"得標件數：{count:,} 件｜平均決標率：{rate_str}<br>"
            f"商工狀態：{html.escape(str(status))}｜資本額：{cap}<br>"
            f"主力服務機關：{html.escape(str(top_ag))}"
        )

    max_x = max(x_values_m) if x_values_m else 1.0

    fig = go.Figure(
        go.Bar(
            x=x_values_m,
            y=y_positions,
            orientation="h",
            width=0.30,
            marker=dict(color=bar_colors, cornerradius=2),
            text=value_labels,
            textposition="outside",
            textfont=dict(size=15, color=value_colors, family=FONT_FAMILY, weight=600),
            cliponaxis=False,
            hovertext=hover_texts,
            hoverinfo="text",
            name="得標總額",
        )
    )

    # 細緻橫向基準線（每列底部分隔感）
    fig.update_layout(annotations=annotations)
    fig.update_xaxes(
        title_text="得標總額（新台幣百萬元）",
        range=[0, max_x * 1.24],
        showgrid=True,
        gridcolor=PALETTE["grid"],
        gridwidth=1,
        zeroline=True,
        zerolinecolor=PALETTE["neutral_bar"],
        zerolinewidth=1,
        tickfont=dict(size=15, color=PALETTE["muted"]),
        title_font=dict(size=15, color=PALETTE["muted"]),
    )
    fig.update_yaxes(
        visible=False,
        range=[-0.48, n - 0.12],
        showgrid=False,
        zeroline=False,
    )

    height = max(290, 94 * n + 68)
    return apply_chart_theme(
        fig,
        title="",
        height=height,
        show_legend=False,
        margin=dict(l=6, r=96, t=12, b=52),
    )


def build_vendor_compare_chart(vendors: list[dict[str, Any]]) -> go.Figure:
    """圖表 #5 Plotly 圖表版本（保留供單元測試與相容使用；主畫面改以 Airtable 表格呈現）。"""
    rows = safe_records(vendors)
    if not rows:
        return make_empty_figure("廠商比較", "請於上方選擇 1–5 家廠商進行比較")

    names = [str(r.get("name") or r.get("tax_id")) for r in rows]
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
        go.Bar(x=names, y=amounts_m, marker=dict(color=colors), showlegend=False),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Bar(x=names, y=counts, marker=dict(color=colors), showlegend=False),
        row=1,
        col=2,
    )
    fig.add_trace(
        go.Bar(x=names, y=rates_pct, marker=dict(color=colors), showlegend=False),
        row=1,
        col=3,
    )
    return apply_chart_theme(fig, title="", height=320, show_legend=False)


def build_vendor_compare_table(vendors: list[dict[str, Any]]) -> pd.DataFrame:
    """整理比較廠商之商工與得標摘要表（DataFrame 格式，供測試與匯出）。"""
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
                "商工狀態": r.get("company_status") or STATUS_NOT_FOUND,
                "資本額": format_ntd(r.get("capital_amount"), compact=True),
                "得標件數": int(r.get("award_count") or 0),
                "得標總額": format_ntd(r.get("award_total"), compact=True),
                "平均決標率": format_pct(r.get("avg_award_rate")),
                "主力服務機關": top_ag,
            }
        )
    return pd.DataFrame(records)


def render_vendor_compare_airtable_html(vendors: list[dict[str, Any]]) -> str:
    """圖表 #5：Airtable 風格單一比較表（完整 16px 廠商名、細線格位、一次看完所有欄位）。"""
    rows = safe_records(vendors)
    if not rows:
        return (
            "<div class='at-empty'>請於上方選擇 1 至 5 家廠商進行比較。</div>"
        )

    max_award = max((float(r.get("award_total") or 0) for r in rows), default=1.0) or 1.0
    body_rows: list[str] = []

    for idx, r in enumerate(rows, start=1):
        name = html.escape(str(r.get("name") or "—"))
        tax_id = html.escape(str(r.get("tax_id") or "—"))
        status = html.escape(str(r.get("company_status") or STATUS_NOT_FOUND))
        capital = html.escape(format_ntd(r.get("capital_amount"), compact=True))
        count = int(r.get("award_count") or 0)
        award_val = float(r.get("award_total") or 0)
        award_str = html.escape(format_ntd(award_val, compact=True))
        pct_width = max(4.0, min(100.0, (award_val / max_award) * 100.0))
        rate_str = html.escape(format_pct(r.get("avg_award_rate")))
        top_ag = "、".join(
            f"{a.get('agency_name')}（{a.get('award_count')}件）"
            for a in (r.get("top_agencies") or [])[:2]
            if a.get("agency_name")
        ) or "—"
        top_ag_safe = html.escape(top_ag)

        bar_color = PALETTE["primary"] if idx == 1 else PALETTE["primary_mid"]
        body_rows.append(
            "<tr>"
            f"<td class='at-idx'>{idx}</td>"
            f"<td class='at-vendor'>{name}</td>"
            f"<td class='at-mono'>{tax_id}</td>"
            f"<td class='at-num'>{capital}</td>"
            f"<td class='at-num'>{count:,} 件</td>"
            "<td class='at-total'>"
            f"<div class='at-total-val'>{award_str}</div>"
            f"<div class='at-bar-track'><div class='at-bar-fill' style='width:{pct_width:.1f}%;background:{bar_color};'></div></div>"
            "</td>"
            f"<td class='at-num at-rate'>{rate_str}</td>"
            f"<td class='at-status'><span class='at-chip'>{status}</span></td>"
            f"<td class='at-agency'>{top_ag_safe}</td>"
            "</tr>"
        )

    return (
        "<div class='at-table-wrap' data-testid='vendor-compare-airtable'>"
        "<table class='at-table'>"
        "<thead><tr>"
        "<th class='at-idx'>#</th>"
        "<th>廠商名稱</th>"
        "<th>統一編號</th>"
        "<th class='at-num'>資本額</th>"
        "<th class='at-num'>得標件數</th>"
        "<th class='at-num'>得標總額</th>"
        "<th class='at-num'>平均決標率</th>"
        "<th>商工狀態</th>"
        "<th>主力服務機關</th>"
        "</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        "</table></div>"
    )


def build_vendor_awards_table(detail: dict[str, Any] | None) -> pd.DataFrame:
    """整理單一廠商明細模式的得標案件表。"""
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

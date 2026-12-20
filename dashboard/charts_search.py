"""標案搜尋與機關／類別分析圖表模組 — WBS 5.4.2（#57，負責人：Mars）。

對應 SD 第 11 節：
- 圖表 #2：採購金額前 10 大機關（橫向長條，`/tender/trend?group_by=agency&top=10`）
- 圖表 #3：標案類別占比（圓環圖，`/tender/trend?group_by=category`）
- 圖表 #7：標案搜尋結果（表格，`/tender/search`）

樣式規範（對齊 Kelly #4／Tim #1 #6）：
- 色盤只用 dashboard/charts.py 的 PALETTE 與 SERIES_COLORS（深灰藍霧灰，不引入亮藍）
- 外層 app.py 已有 Swiss 節標題（01 — …），圖表本身傳 title="" 避免重複標題
- 動態文字放進 Plotly annotation／hover 前一律 html.escape()
- 圖表函式是純函式：不呼叫 API；空資料回傳 make_empty_figure()，不拋例外
"""

from __future__ import annotations

import html
from typing import Any

import pandas as pd
import plotly.graph_objects as go

from dashboard.api_client import CATEGORY_OPTIONS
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

# ── 設定 ──────────────────────────────────────────────

# 佔位廠商（統編查不到商工資料），契約第 1 節
PLACEHOLDER_TAX_ID = "00000000"
PLACEHOLDER_VENDOR_LABEL = "未提供統編廠商"

# 圖表 #2：前三名色階，第 4 名以後弱化
TOP3_COLORS = [
    PALETTE["primary"],       # #1 深灰藍
    PALETTE["primary_mid"],   # #2 霧灰藍
    PALETTE["primary_soft"],  # #3 淺霧灰藍
]
AGENCY_AMOUNT_UNIT = 1e8      # X 軸以「億元」繪製
AGENCY_X_HEADROOM = 1.28      # X 軸右側留白，避免金額標籤被裁切

# 圖表 #3：占比低於此值的切片不印文字，避免半寬欄位標籤重疊
CATEGORY_MIN_TEXT_SHARE = 0.03
CATEGORY_HOLE = 0.58

# 圖表 #7：狀態中文
STATUS_LABELS = {
    "awarded": "已決標",
    "open": "招標中",
    "failed": "流標／廢標",
}

EMPTY_TEXT = "—"

# 圖表 #7：金額欄（整數顯示、可排序）
AMOUNT_COLUMNS = ["預算金額", "決標金額"]


# ── 共用小工具 ────────────────────────────────────────


def _to_float(value: Any) -> float:
    """把金額轉成 float；None 或無法轉換時視為 0。"""
    if value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _award_total_of(row: dict[str, Any]) -> float:
    """排序用：取決標總額。"""
    return _to_float(row.get("award_total"))


def _tender_count_of(row: dict[str, Any]) -> float:
    """排序用：取標案件數。"""
    return _to_float(row.get("tender_count"))


def _rank_color(rank: int) -> str:
    """名次 → 長條顏色。"""
    if 1 <= rank <= len(TOP3_COLORS):
        return TOP3_COLORS[rank - 1]
    return PALETTE["neutral_bar"]


# ── 圖表 #2：採購金額前 10 大機關 ──────────────────────


def build_top_agencies_chart(rows: list[dict[str, Any]]) -> go.Figure:
    """圖表 #2：採購金額前 10 大機關（橫向長條，完整機關名放在橫條正上方）。

    半寬欄位放不下長機關名，所以隱藏 Y 軸，改用 annotation 把名稱放在長條上方，絕不截斷。
    """
    data = safe_records(rows)
    # 沒有任何有效決標金額時不畫圖
    valid = [r for r in data if _award_total_of(r) > 0]
    if not valid:
        return make_empty_figure("", message="此篩選區間查無機關決標資料")

    # 由大到小排名，#1 放最上方（y = n - 1）
    ranked = sorted(valid, key=_award_total_of, reverse=True)
    n = len(ranked)

    y_positions = []
    x_values = []
    bar_colors = []
    value_labels = []
    hover_texts = []
    annotations = []

    for idx, r in enumerate(ranked):
        rank = idx + 1
        y_pos = n - 1 - idx
        name = html.escape(str(r.get("group") or r.get("group_code") or EMPTY_TEXT))
        code = html.escape(str(r.get("group_code") or EMPTY_TEXT))
        award_count = int(_to_float(r.get("award_count")))
        tender_count = int(_to_float(r.get("tender_count")))
        rate_str = format_pct(r.get("avg_award_rate"))

        y_positions.append(y_pos)
        x_values.append(_award_total_of(r) / AGENCY_AMOUNT_UNIT)
        bar_colors.append(_rank_color(rank))
        value_labels.append(format_ntd(r.get("award_total"), compact=True))

        # 前三名名稱用主色，其餘用較淡的灰藍
        name_color = "#4A5870"
        if rank <= len(TOP3_COLORS):
            name_color = PALETTE["primary"]

        annotations.append(
            dict(
                x=0,
                xref="x",
                xanchor="left",
                y=y_pos + 0.24,
                yref="y",
                yanchor="bottom",
                text=(
                    f"<span style='font-weight:700;'>#{rank:02d}</span>"
                    f"  <span style='font-weight:600;'>{name}</span>"
                    f"  <span style='color:{PALETTE['primary_mid']};font-size:14px;'>"
                    f"（{tender_count:,} 件 · 決標率 {rate_str}）</span>"
                ),
                showarrow=False,
                align="left",
                font=dict(size=15, family=FONT_FAMILY, color=name_color),
            )
        )

        hover_texts.append(
            f"<b>#{rank} {name}</b>（代碼：{code}）<br>"
            f"決標總額：{format_ntd(r.get('award_total'), compact=False)}<br>"
            f"預算總額：{format_ntd(r.get('budget_total'), compact=False)}<br>"
            f"決標公告 {award_count:,} 則／標案 {tender_count:,} 件<br>"
            f"平均決標率：{rate_str}"
        )

    max_x = max(x_values)

    fig = go.Figure(
        go.Bar(
            x=x_values,
            y=y_positions,
            orientation="h",
            width=0.30,
            marker=dict(color=bar_colors, cornerradius=2),
            text=value_labels,
            textposition="outside",
            textfont=dict(size=14, color=PALETTE["primary"], family=FONT_FAMILY),
            cliponaxis=False,
            hovertext=hover_texts,
            hoverinfo="text",
            name="決標總額",
        )
    )
    fig.update_layout(annotations=annotations)
    fig.update_xaxes(
        title_text="決標總額（新台幣億元）",
        range=[0, max_x * AGENCY_X_HEADROOM],
        showgrid=True,
        gridcolor=PALETTE["grid"],
        zeroline=True,
        zerolinecolor=PALETTE["neutral_bar"],
        tickfont=dict(size=14, color=PALETTE["muted"]),
        title_font=dict(size=14, color=PALETTE["muted"]),
    )
    fig.update_yaxes(visible=False, range=[-0.48, n - 0.12], showgrid=False, zeroline=False)

    return apply_chart_theme(
        fig,
        title="",
        height=max(290, 84 * n + 68),
        show_legend=False,
        margin=dict(l=6, r=80, t=12, b=52),
    )


# ── 圖表 #3：標案類別占比 ─────────────────────────────


def _category_label(row: dict[str, Any]) -> str:
    """類別顯示名稱：代碼 + 名稱；API 沒給名稱時用 CATEGORY_OPTIONS 補。"""
    code = str(row.get("group_code") or "").strip()
    name = str(row.get("group") or "").strip()
    if not name or name == code:
        name = CATEGORY_OPTIONS.get(code, "")
    return f"{code} {name}".strip() or EMPTY_TEXT


def build_category_share_chart(rows: list[dict[str, Any]]) -> go.Figure:
    """圖表 #3：標案類別占比（圓環圖）。

    - 預設依決標總額計算占比；決標總額全為 0／null 時改用標案件數，並在中央註明口徑
    - 切片只印百分比，完整名稱放下方圖例，避免半寬欄位標籤重疊
    """
    data = safe_records(rows)

    # 決定口徑：有決標金額就用金額，否則退回件數
    basis = "amount"
    value_getter = _award_total_of
    if not any(_award_total_of(r) > 0 for r in data):
        basis = "count"
        value_getter = _tender_count_of

    valid = [r for r in data if value_getter(r) > 0]
    if not valid:
        return make_empty_figure("", message="此篩選區間查無有效類別資料")

    ordered = sorted(valid, key=value_getter, reverse=True)
    values = [value_getter(r) for r in ordered]
    total_value = sum(values)

    labels = []
    texts = []
    customdata = []
    for r, v in zip(ordered, values):
        labels.append(_category_label(r))
        # 太小的切片不印文字
        share = v / total_value
        if share >= CATEGORY_MIN_TEXT_SHARE:
            texts.append(f"{share * 100:.1f}%")
        else:
            texts.append("")
        customdata.append(
            [
                f"{int(_to_float(r.get('tender_count'))):,}",
                f"{int(_to_float(r.get('award_count'))):,}",
                format_ntd(r.get("award_total"), compact=False),
                format_ntd(r.get("budget_total"), compact=False),
                format_pct(r.get("avg_award_rate")),
            ]
        )

    # 色盤循環使用，類別超過 8 個也不會缺色
    colors = []
    for i in range(len(ordered)):
        colors.append(SERIES_COLORS[i % len(SERIES_COLORS)])

    fig = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            hole=CATEGORY_HOLE,
            sort=False,
            direction="clockwise",
            marker=dict(colors=colors, line=dict(color=PALETTE["bg"], width=2)),
            text=texts,
            textinfo="text",
            textposition="inside",
            insidetextfont=dict(color=PALETTE["bg"], size=13, family=FONT_FAMILY),
            customdata=customdata,
            hovertemplate=(
                "<b>%{label}</b><br>"
                "占比：%{percent}<br>"
                "標案 %{customdata[0]} 件｜決標公告 %{customdata[1]} 則<br>"
                "決標總額：%{customdata[2]}<br>"
                "預算總額：%{customdata[3]}<br>"
                "平均決標率：%{customdata[4]}<extra></extra>"
            ),
        )
    )

    # 圓環中央：總額與口徑
    total_tenders = sum(_tender_count_of(r) for r in ordered)
    if basis == "amount":
        center_main = html.escape(format_ntd(total_value, compact=True))
        center_note = f"決標總額 · {int(total_tenders):,} 件"
    else:
        center_main = f"{int(total_value):,} 件"
        center_note = "依標案件數（無決標金額）"
    fig.add_annotation(
        text=(
            f"<span style='font-size:18px;font-weight:700;'>{center_main}</span><br>"
            f"<span style='font-size:12px;color:{PALETTE['muted']};'>{center_note}</span>"
        ),
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font=dict(family=FONT_FAMILY, color=PALETTE["navy"]),
    )

    fig = apply_chart_theme(
        fig,
        title="",
        height=420,
        show_legend=True,
        margin=dict(l=8, r=8, t=12, b=12),
    )
    # 圖例放圖下方，完整類別名稱不擠在切片上
    fig.update_layout(
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.04,
            xanchor="left",
            x=0,
            font=dict(size=13, family=FONT_FAMILY, color=PALETTE["navy"]),
        )
    )
    return fig


# ── 圖表 #7：標案搜尋結果表格 ─────────────────────────


def format_vendor(vendor: dict[str, Any]) -> str:
    """一家得標廠商的顯示文字。

    - 有效統編：廠商名（12345678）
    - 佔位統編 00000000、統編為空、或名稱為 UNKNOWN：顯示「未提供統編廠商」，不印括號
    """
    name = str(vendor.get("name") or "").strip()
    tax_id = str(vendor.get("tax_id") or "").strip()

    if not tax_id or tax_id == PLACEHOLDER_TAX_ID:
        if not name or name.upper() == "UNKNOWN":
            return PLACEHOLDER_VENDOR_LABEL
        return name
    if not name:
        return f"（{tax_id}）"
    return f"{name}（{tax_id}）"


def _format_vendors(vendors: Any) -> str:
    """多家廠商（共同得標）用頓號串接；同名重複只列一次。"""
    labels: list[str] = []
    for v in safe_records(vendors):
        label = format_vendor(v)
        if label not in labels:
            labels.append(label)
    if not labels:
        return EMPTY_TEXT
    return "、".join(labels)


def _format_category(item: dict[str, Any]) -> str:
    """分類：代碼 + 名稱；API 沒給名稱時用 CATEGORY_OPTIONS 補。"""
    code = str(item.get("category") or "").strip()
    name = str(item.get("category_name") or "").strip()
    if not name:
        name = CATEGORY_OPTIONS.get(code, "")
    return f"{code} {name}".strip() or EMPTY_TEXT


def _amount_or_none(value: Any) -> int | None:
    """金額欄：四捨五入到元、保留整數供排序；None 或無法轉換時回傳 None。"""
    if value is None:
        return None
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _format_status(status: Any) -> str:
    """狀態英文代碼 → 中文。"""
    key = str(status or "").strip()
    return STATUS_LABELS.get(key, key or EMPTY_TEXT)


def _rate_pct_or_none(rate: Any) -> float | None:
    """把 0~1 的決標率轉成百分比數值（0.934 -> 93.4）；缺值回傳 None。"""
    if rate is None:
        return None
    try:
        value = float(rate)
    except (TypeError, ValueError):
        return None
    return round(value * 100, 1)


def build_search_results_table(search_payload: dict[str, Any] | None) -> pd.DataFrame:
    """圖表 #7：標案搜尋結果表格（/tender/search）。

    金額欄保留數值，點欄位標題可依金額大小排序；跨頁排序由上方「排序欄位／方向」交給後端。
    """
    items = safe_records((search_payload or {}).get("items"))
    records = []
    for it in items:
        records.append(
            {
                "標案識別碼": it.get("tender_id") or EMPTY_TEXT,
                "招標機關": it.get("agency_name") or EMPTY_TEXT,
                "標案名稱": it.get("title") or EMPTY_TEXT,
                "分類": _format_category(it),
                "狀態": _format_status(it.get("status")),
                "公告日期": it.get("announce_date") or EMPTY_TEXT,
                "決標日期": it.get("award_date") or EMPTY_TEXT,
                # 金額保留數值（SD 第 11 節：可排序表格），缺值為 NaN，由 st.dataframe 顯示空白
                "預算金額": _amount_or_none(it.get("budget_amount")),
                "決標金額": _amount_or_none(it.get("award_amount")),
                # 決標率保留數值（百分比、小數 1 位），點欄位標題才會依大小排序，不會照字面排
                "決標率（%）": _rate_pct_or_none(it.get("award_rate")),
                "得標廠商": _format_vendors(it.get("vendors")),
            }
        )
    df = pd.DataFrame(records)
    # 金額欄用可為空的整數型別（Int64）：顯示 264000 而不是 264000.0，缺值顯示空白，仍可依數值排序
    for col in AMOUNT_COLUMNS:
        if col in df.columns:
            df[col] = df[col].astype("Int64")
    return df

"""WBS 5.4.2（#57）圖表 #2、#3、#7 單元測試。"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from dashboard.charts import PALETTE, SERIES_COLORS
from dashboard.charts_search import (
    PLACEHOLDER_VENDOR_LABEL,
    build_category_share_chart,
    build_search_results_table,
    build_top_agencies_chart,
    format_vendor,
)

MOCK_DIR = Path(__file__).resolve().parents[2] / "docs" / "api" / "mock"
FORBIDDEN_BRIGHT_BLUE = "#bfdbfe"


def _agency_rows(n: int) -> list[dict]:
    rows = []
    for idx in range(n):
        rows.append(
            {
                "group": f"國立臺灣大學醫學院附設醫院第 {idx} 分院資訊室",
                "group_code": f"A.{idx}",
                "tender_count": 10 + idx,
                "budget_total": (idx + 1) * 1.1e8,
                "award_count": 10 + idx,
                "award_total": (idx + 1) * 1e8,
                "avg_award_rate": 0.9,
            }
        )
    return rows


# ── 圖表 #2 ───────────────────────────────────────────


def test_top_agencies_empty_returns_placeholder() -> None:
    fig = build_top_agencies_chart([])
    assert len(fig.data) == 0
    assert "查無" in fig.layout.annotations[0].text


def test_top_agencies_all_null_amount_returns_placeholder() -> None:
    rows = _agency_rows(3)
    for r in rows:
        r["award_total"] = None
    fig = build_top_agencies_chart(rows)
    assert len(fig.data) == 0


def test_top_agencies_sorted_desc_rank1_on_top() -> None:
    # 故意打亂順序傳入
    rows = list(reversed(_agency_rows(5)))
    fig = build_top_agencies_chart(rows)
    bar = fig.data[0]
    # y 最大者（最上方）必須是金額最大的機關
    top_index = list(bar.y).index(max(bar.y))
    assert bar.x[top_index] == max(bar.x)
    # #01 annotation 對應最大金額
    first = fig.layout.annotations[0].text
    assert "#01" in first
    assert "第 4 分院" in first


def test_top_agencies_full_name_not_truncated_and_escaped() -> None:
    rows = _agency_rows(1)
    rows[0]["group"] = "<b>超長機關名稱</b>財政部財政資訊中心"
    fig = build_top_agencies_chart(rows)
    text = fig.layout.annotations[0].text
    assert "&lt;b&gt;超長機關名稱&lt;/b&gt;財政部財政資訊中心" in text
    # 名稱不放 Y 軸
    assert fig.layout.yaxis.visible is False


def test_top_agencies_palette_and_headroom() -> None:
    fig = build_top_agencies_chart(_agency_rows(10))
    colors = list(fig.data[0].marker.color)
    assert colors[0] == PALETTE["primary"]
    assert colors[3] == PALETTE["neutral_bar"]
    assert FORBIDDEN_BRIGHT_BLUE not in colors
    # X 軸右側留白，金額標籤不被裁切
    assert fig.layout.xaxis.range[1] > max(fig.data[0].x)


def test_top_agencies_with_mock_json() -> None:
    rows = json.loads((MOCK_DIR / "trend_agency.json").read_text(encoding="utf-8"))
    fig = build_top_agencies_chart(rows)
    assert len(fig.data) == 1


# ── 圖表 #3 ───────────────────────────────────────────


def _category_rows() -> list[dict]:
    return [
        {"group": "其他電腦服務", "group_code": "849", "tender_count": 50,
         "award_count": 50, "award_total": 5e8, "budget_total": 6e8, "avg_award_rate": 0.9},
        {"group": "軟體執行服務", "group_code": "842", "tender_count": 80,
         "award_count": 80, "award_total": 9e8, "budget_total": 1e9, "avg_award_rate": 0.92},
        {"group": "", "group_code": "845", "tender_count": 1,
         "award_count": 1, "award_total": 1e6, "budget_total": 1e6, "avg_award_rate": 1.0},
    ]


def test_category_empty_returns_placeholder() -> None:
    fig = build_category_share_chart([])
    assert len(fig.data) == 0


def test_category_sorted_desc_and_name_fallback() -> None:
    fig = build_category_share_chart(_category_rows())
    pie = fig.data[0]
    assert pie.labels[0].startswith("842")
    # 名稱缺漏時用 CATEGORY_OPTIONS 補
    assert "845 辦公室機器及設備(包括電腦)之維修服務" in pie.labels


def test_category_small_slice_hides_text_and_uses_percent_only() -> None:
    fig = build_category_share_chart(_category_rows())
    pie = fig.data[0]
    assert pie.textinfo == "text"
    # 845 占比 < 3%，不印文字
    assert pie.text[-1] == ""
    assert pie.text[0].endswith("%")


def test_category_colors_cycle_beyond_palette() -> None:
    rows = []
    for idx in range(11):
        rows.append({"group": f"類別{idx}", "group_code": str(idx), "tender_count": 1,
                     "award_count": 1, "award_total": (idx + 1) * 1e6})
    fig = build_category_share_chart(rows)
    colors = list(fig.data[0].marker.colors)
    assert len(colors) == 11
    for c in colors:
        assert c in SERIES_COLORS


def test_category_falls_back_to_tender_count_when_no_amount() -> None:
    rows = _category_rows()
    for r in rows:
        r["award_total"] = None
    fig = build_category_share_chart(rows)
    assert list(fig.data[0].values)[0] == 80
    assert "件數" in fig.layout.annotations[0].text


def test_category_hover_has_full_metrics() -> None:
    fig = build_category_share_chart(_category_rows())
    template = fig.data[0].hovertemplate
    assert "決標總額" in template
    assert "預算總額" in template
    assert "平均決標率" in template


# ── 圖表 #7 ───────────────────────────────────────────


def test_format_vendor_variants() -> None:
    assert format_vendor({"tax_id": "12345678", "name": "甲公司"}) == "甲公司（12345678）"
    assert format_vendor({"tax_id": "00000000", "name": "UNKNOWN"}) == PLACEHOLDER_VENDOR_LABEL
    assert format_vendor({"tax_id": None, "name": "UNKNOWN"}) == PLACEHOLDER_VENDOR_LABEL
    assert format_vendor({"tax_id": None, "name": "某單位"}) == "某單位"


def test_search_table_never_shows_none_or_placeholder_ubn() -> None:
    payload = json.loads((MOCK_DIR / "search.json").read_text(encoding="utf-8"))
    df = build_search_results_table(payload)
    assert len(df) == len(payload["items"])
    joined = " ".join(df["得標廠商"].tolist())
    assert "None" not in joined
    assert "00000000" not in joined


def test_search_table_formats_amount_status_and_category() -> None:
    payload = {
        "items": [
            {
                "tender_id": "A.1|115-1",
                "agency_name": "某機關",
                "title": "某標案",
                "category": "842",
                "category_name": None,
                "status": "awarded",
                "announce_date": "2026-01-01",
                "award_date": None,
                "budget_amount": 4800000,
                "award_amount": None,
                "award_rate": None,
                "vendors": [
                    {"tax_id": "12345678", "name": "甲公司"},
                    {"tax_id": "23456789", "name": "乙公司"},
                ],
            }
        ]
    }
    row = build_search_results_table(payload).iloc[0]
    # 金額保留數值，表格才能依金額排序
    assert row["預算金額"] == 4800000
    assert pd.isna(row["決標金額"])

    assert row["決標日期"] == "—"
    assert row["狀態"] == "已決標"
    assert row["分類"] == "842 軟體執行服務"
    assert row["得標廠商"] == "甲公司（12345678）、乙公司（23456789）"


def test_search_table_amounts_are_sortable_integers() -> None:
    payload = {"items": [
        {"tender_id": "a", "budget_amount": 264000.0, "award_amount": 261000.4},
        {"tender_id": "b", "budget_amount": None, "award_amount": 1500000},
    ]}
    df = build_search_results_table(payload)
    # 整數型別：顯示不帶 .0，缺值為空，可依數值排序
    assert str(df["預算金額"].dtype) == "Int64"
    assert str(df["決標金額"].dtype) == "Int64"
    assert df["決標金額"].tolist() == [261000, 1500000]
    assert pd.isna(df["預算金額"].iloc[1])
    assert df.sort_values("決標金額", ascending=False)["標案識別碼"].tolist() == ["b", "a"]


def test_search_table_award_rate_sorts_numerically() -> None:
    payload = {"items": [
        {"tender_id": "a", "award_rate": 0.095},
        {"tender_id": "b", "award_rate": 0.1},
        {"tender_id": "c", "award_rate": None},
    ]}
    df = build_search_results_table(payload)
    # 數值欄：9.5 要排在 10.0 前面（文字排序會相反），缺值為空
    assert df["決標率（%）"].tolist()[:2] == [9.5, 10.0]
    assert pd.isna(df["決標率（%）"].iloc[2])
    assert df.sort_values("決標率（%）")["標案識別碼"].tolist()[:2] == ["a", "b"]


def test_search_table_empty_payload() -> None:
    assert build_search_results_table(None).empty
    assert build_search_results_table({"items": []}).empty

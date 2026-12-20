"""WBS 5.4.3（#58）趨勢圖表 #1、#6 單元測試。"""

from __future__ import annotations

from dashboard.charts_trend import (
    build_award_rate_trend_chart,
    build_monthly_trend_chart,
)


def _sample_months(n: int = 3) -> list[dict]:
    rows = []
    for idx in range(n):
        year = 2024 + idx // 12
        month = (idx % 12) + 1
        rows.append(
            {
                "period": f"{year}-{month:02d}",
                "tender_count": 300 + idx * 5,
                "budget_total": (10 + idx) * 1e8,
                "award_count": 290 + idx * 5,
                "award_total": (9.2 + idx) * 1e8,
                "avg_award_rate": 0.91 + (idx % 5) * 0.01,
            }
        )
    return rows


def test_monthly_trend_chart_empty_returns_placeholder() -> None:
    fig = build_monthly_trend_chart([])
    assert len(fig.data) == 0
    assert fig.layout.annotations


def test_monthly_trend_chart_sorts_periods_and_marks_peak() -> None:
    unsorted = list(reversed(_sample_months(4)))
    fig = build_monthly_trend_chart(unsorted)

    assert len(fig.data) == 3  # Bar + 預算線 + 決標線
    assert list(fig.data[0].x) == ["2024-01", "2024-02", "2024-03", "2024-04"]
    assert fig.data[0].marker.color == "#A8B4C4"
    assert (fig.layout.title.text or "") == ""
    assert fig.layout.hovermode == "x unified"
    assert any("高峰" in (a.text or "") for a in fig.layout.annotations)


def test_monthly_trend_chart_handles_36_months_and_null_amounts() -> None:
    rows = _sample_months(36)
    rows[5]["budget_total"] = None
    rows[5]["award_total"] = None
    fig = build_monthly_trend_chart(rows)

    assert len(fig.data[0].x) == 36
    assert fig.data[1].y[5] is None
    assert fig.data[2].y[5] is None
    assert fig.layout.xaxis.tickangle == -35


def test_award_rate_chart_quarter_shows_labels_and_mean_line() -> None:
    rows = [
        {"period": "2024-Q2", "award_count": 100, "award_total": 5e8, "avg_award_rate": 0.94},
        {"period": "2024-Q1", "award_count": 120, "award_total": 6e8, "avg_award_rate": 0.92},
    ]
    fig = build_award_rate_trend_chart(rows)

    assert len(fig.data) == 1
    assert list(fig.data[0].x) == ["2024-Q1", "2024-Q2"]
    assert "text" in fig.data[0].mode
    assert any("區間平均 93.0%" in (a.text or "") for a in fig.layout.annotations)


def test_award_rate_chart_hides_inline_labels_for_36_months() -> None:
    fig = build_award_rate_trend_chart(_sample_months(36))
    assert fig.data[0].mode == "lines+markers"
    assert fig.layout.xaxis.tickangle == -35


def test_award_rate_chart_all_null_returns_empty_figure() -> None:
    rows = [
        {"period": "2024-Q1", "award_count": 10, "award_total": None, "avg_award_rate": None},
    ]
    fig = build_award_rate_trend_chart(rows)
    assert len(fig.data) == 0
    assert any("查無有效決標率資料" in (a.text or "") for a in fig.layout.annotations)

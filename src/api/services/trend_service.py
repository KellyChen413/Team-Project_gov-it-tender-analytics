"""GET /tender/trend 商業邏輯與參數驗證層。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from src.api.repositories.trend_repository import TrendFilter, TrendRepository
from src.api.schemas.trend import (
    TrendGranularity,
    TrendGroupBy,
    TrendGroupItem,
    TrendPeriodItem,
)

DEFAULT_YEAR_FROM = 2024


class TrendValidationError(ValueError):
    """查詢參數組合不合法（對應 HTTP 400）。"""


def _to_number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _to_rate(value: Any) -> float | None:
    if value is None:
        return None
    return round(float(value), 3)


class TrendService:
    """封裝採購趨勢查詢之驗證與模型轉換。"""

    def __init__(self, repo: TrendRepository) -> None:
        self._repo = repo

    def get_trend(
        self,
        *,
        granularity: TrendGranularity = "month",
        group_by: TrendGroupBy = "none",
        year_from: int | None = None,
        year_to: int | None = None,
        agency: str | None = None,
        category: str | None = None,
        top: int = 10,
    ) -> list[TrendPeriodItem] | list[TrendGroupItem]:
        resolved_from = year_from if year_from is not None else DEFAULT_YEAR_FROM
        resolved_to = year_to if year_to is not None else date.today().year

        if resolved_from > resolved_to:
            raise TrendValidationError("year_from 不可大於 year_to")

        filters = TrendFilter(
            year_from=resolved_from,
            year_to=resolved_to,
            agency=agency.strip() if agency and agency.strip() else None,
            category=category.strip() if category and category.strip() else None,
        )

        if group_by == "none":
            rows = self._repo.fetch_period_trend(filters, granularity)
            return [
                TrendPeriodItem(
                    period=str(row["period"]),
                    tender_count=int(row["tender_count"]),
                    budget_total=_to_number(row["budget_total"]),
                    award_count=int(row["award_count"]),
                    award_total=_to_number(row["award_total"]),
                    avg_award_rate=_to_rate(row["avg_award_rate"]),
                )
                for row in rows
            ]

        rows = self._repo.fetch_group_trend(filters, group_by, top)
        return [
            TrendGroupItem(
                group=str(row["group_name"]),
                group_code=str(row["group_code"]),
                tender_count=int(row["tender_count"]),
                budget_total=_to_number(row["budget_total"]),
                award_count=int(row["award_count"]),
                award_total=_to_number(row["award_total"]),
                avg_award_rate=_to_rate(row["avg_award_rate"]),
            )
            for row in rows
        ]

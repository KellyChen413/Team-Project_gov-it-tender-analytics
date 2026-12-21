"""GET /tender/trend 資料存取層（僅讀取 core schema）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from src.api.schemas.trend import TrendGranularity, TrendGroupBy

_EFFECTIVE_DATE = "a.announce_date"

_PERIOD_EXPR: dict[TrendGranularity, str] = {
    "month": f"to_char({_EFFECTIVE_DATE}, 'YYYY-MM')",
    "quarter": (
        f"to_char({_EFFECTIVE_DATE}, 'YYYY') || '-Q' || "
        f"EXTRACT(QUARTER FROM {_EFFECTIVE_DATE})::int"
    ),
    "year": f"to_char({_EFFECTIVE_DATE}, 'YYYY')",
}


@dataclass(frozen=True)
class TrendFilter:
    """採購趨勢共用篩選條件。"""

    year_from: int
    year_to: int
    agency: str | None = None
    category: str | None = None

    @property
    def date_from(self) -> date:
        return date(self.year_from, 1, 1)

    @property
    def date_to(self) -> date:
        return date(self.year_to, 12, 31)


class TrendRepository:
    """負責執行 core schema 之採購趨勢聚合查詢。"""

    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def _build_where(filters: TrendFilter) -> tuple[str, dict[str, Any]]:
        clauses = [f"{_EFFECTIVE_DATE} BETWEEN :date_from AND :date_to"]
        params: dict[str, Any] = {
            "date_from": filters.date_from,
            "date_to": filters.date_to,
        }
        if filters.agency:
            clauses.append("tc.agency_code = :agency")
            params["agency"] = filters.agency
        if filters.category:
            clauses.append("tc.category_code = :category")
            params["category"] = filters.category
        return " AND ".join(clauses), params

    def fetch_period_trend(
        self,
        filters: TrendFilter,
        granularity: TrendGranularity,
    ) -> list[dict[str, Any]]:
        """依月／季／年彙整時間序列。"""
        period_expr = _PERIOD_EXPR[granularity]
        where_sql, params = self._build_where(filters)
        sql = text(
            f"""
            SELECT
                {period_expr} AS period,
                COUNT(DISTINCT tc.tender_id)::int AS tender_count,
                SUM(a.budget_amount) AS budget_total,
                COUNT(a.notice_no)::int AS award_count,
                SUM(a.award_amount) AS award_total,
                AVG(a.award_amount / a.budget_amount)
                    FILTER (
                        WHERE a.budget_amount IS NOT NULL
                          AND a.budget_amount > 0
                          AND a.award_amount IS NOT NULL
                          AND a.award_amount >= 0
                          AND NOT EXISTS (
                              SELECT 1
                              FROM core.award_flag af
                              WHERE af.notice_no = a.notice_no
                                AND af.flag_code = 'over_budget_5x'
                          )
                    ) AS avg_award_rate
            FROM core.award a
            JOIN core.tender_case tc ON tc.tender_id = a.tender_id
            WHERE {where_sql}
            GROUP BY period
            ORDER BY period ASC
            """
        )
        rows = self._db.execute(sql, params).mappings().all()
        return [dict(r) for r in rows]

    def fetch_group_trend(
        self,
        filters: TrendFilter,
        group_by: TrendGroupBy,
        top: int,
    ) -> list[dict[str, Any]]:
        """依機關或標的分類彙整分組排行（按 award_total 由高到低取前 top 名）。"""
        where_sql, params = self._build_where(filters)
        params["top"] = top

        if group_by == "agency":
            group_name_expr = "ag.agency_name"
            group_code_expr = "ag.agency_code"
            extra_join = "JOIN core.agency ag ON ag.agency_code = tc.agency_code"
        elif group_by == "category":
            group_name_expr = "cat.category_name"
            group_code_expr = "cat.category_code"
            extra_join = "JOIN core.category cat ON cat.category_code = tc.category_code"
        else:
            raise ValueError(f"不支援的分組方式：{group_by}")

        sql = text(
            f"""
            SELECT
                {group_name_expr} AS group_name,
                {group_code_expr} AS group_code,
                COUNT(DISTINCT tc.tender_id)::int AS tender_count,
                SUM(a.budget_amount) AS budget_total,
                COUNT(a.notice_no)::int AS award_count,
                SUM(a.award_amount) AS award_total,
                AVG(a.award_amount / a.budget_amount)
                    FILTER (
                        WHERE a.budget_amount IS NOT NULL
                          AND a.budget_amount > 0
                          AND a.award_amount IS NOT NULL
                          AND a.award_amount >= 0
                          AND NOT EXISTS (
                              SELECT 1
                              FROM core.award_flag af
                              WHERE af.notice_no = a.notice_no
                                AND af.flag_code = 'over_budget_5x'
                          )
                    ) AS avg_award_rate
            FROM core.award a
            JOIN core.tender_case tc ON tc.tender_id = a.tender_id
            {extra_join}
            WHERE {where_sql}
            GROUP BY {group_code_expr}, {group_name_expr}
            ORDER BY award_total DESC NULLS LAST, {group_code_expr} ASC
            LIMIT :top
            """
        )
        rows = self._db.execute(sql, params).mappings().all()
        return [dict(r) for r in rows]

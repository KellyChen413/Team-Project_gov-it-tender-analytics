"""標案搜尋資料存取層（WBS 5.1，對齊 db/schema.sql v2.2 core schema）。

資料口徑：
1. 一筆結果 = 一個標案（core.tender_case）。只列出有決標公告的標案。
2. 分批決標（同一標案有多則決標公告）時合併成一筆：
   金額與預算為各批加總，公告日期取最早一批，決標日期取最晚一批。
3. 年度篩選依決標公告日期（core.award.announce_date），和 /tender/vendor 一致。
4. 只查 core schema，不碰 staging 與個資欄位。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Sequence

from sqlalchemy import Date, bindparam, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from src.common.db import DatabaseUnavailableError

# ---------------------------------------------------------------------------
# 設定
# ---------------------------------------------------------------------------

# 佔位廠商統編（統編查不到時使用）
PLACEHOLDER_UBN = "00000000"
PLACEHOLDER_NAME = "UNKNOWN"

# 可排序欄位：API 參數名稱 → SQL 欄位（白名單，避免 SQL injection）
SORT_COLUMNS = {
    "announce_date": "agg.announce_date",
    "budget_amount": "agg.budget_amount",
    "award_amount": "agg.award_amount",
}

# 排序方向白名單
SORT_ORDERS = {
    "asc": "ASC",
    "desc": "DESC",
}


@dataclass(frozen=True)
class SearchFilter:
    """標案搜尋條件。"""

    year_from: int
    year_to: int
    keyword: str | None = None
    agency: str | None = None
    category: str | None = None
    budget_min: int | None = None
    budget_max: int | None = None

    @property
    def date_from(self) -> date:
        return date(self.year_from, 1, 1)

    @property
    def date_to(self) -> date:
        return date(self.year_to, 12, 31)


def escape_like(keyword: str) -> str:
    """跳脫 LIKE 的萬用字元，讓使用者輸入的 % 和 _ 當成一般文字。"""
    escaped = keyword.replace("\\", "\\\\")
    escaped = escaped.replace("%", "\\%")
    escaped = escaped.replace("_", "\\_")
    return escaped


class SearchRepository:
    """封裝標案搜尋的 SQL 查詢。"""

    def __init__(self, session: Session) -> None:
        self._session = session

    def _keyword_clause(self) -> str:
        """關鍵字比對條件：PostgreSQL 用 ILIKE 才能吃到 pg_trgm 索引（ix_tender_title_trgm）；
        SQLite（單元測試）不支援 ILIKE，改用 LOWER + LIKE。"""
        dialect_name = self._session.get_bind().dialect.name
        if dialect_name == "postgresql":
            return "tc.title ILIKE :keyword ESCAPE '\\'"
        return "LOWER(tc.title) LIKE LOWER(:keyword) ESCAPE '\\'"

    def _build_where(self, filters: SearchFilter) -> tuple[str, dict[str, Any]]:
        """組出 WHERE 條件與參數；所有值都走參數綁定。"""
        clauses = [
            "agg.announce_date >= :date_from",
            "agg.announce_date <= :date_to",
        ]
        params: dict[str, Any] = {
            "date_from": filters.date_from,
            "date_to": filters.date_to,
        }
        if filters.keyword:
            clauses.append(self._keyword_clause())
            params["keyword"] = "%" + escape_like(filters.keyword) + "%"
        if filters.agency:
            clauses.append("tc.agency_code = :agency")
            params["agency"] = filters.agency
        if filters.category:
            clauses.append("tc.category_code = :category")
            params["category"] = filters.category
        if filters.budget_min is not None:
            clauses.append("agg.budget_amount >= :budget_min")
            params["budget_min"] = filters.budget_min
        if filters.budget_max is not None:
            clauses.append("agg.budget_amount <= :budget_max")
            params["budget_max"] = filters.budget_max
        return " AND ".join(clauses), params

    # 每個標案的決標彙總（分批決標合併成一筆）
    _AWARD_AGG_CTE = """
        WITH agg AS (
            SELECT
                tender_id,
                MIN(announce_date) AS announce_date,
                MAX(award_date)    AS award_date,
                SUM(award_amount)  AS award_amount,
                SUM(budget_amount) AS budget_amount
            FROM core.award
            GROUP BY tender_id
        )
    """

    def count_tenders(self, filters: SearchFilter) -> int:
        """符合條件的標案總數（給分頁用）。"""
        where_sql, params = self._build_where(filters)
        stmt = text(
            self._AWARD_AGG_CTE
            + f"""
            SELECT COUNT(*) AS total
            FROM core.tender_case tc
            JOIN agg ON agg.tender_id = tc.tender_id
            WHERE {where_sql}
            """
        ).bindparams(
            bindparam("date_from", type_=Date),
            bindparam("date_to", type_=Date),
        )
        try:
            row = self._session.execute(stmt, params).mappings().one()
        except OperationalError as exc:
            raise DatabaseUnavailableError("資料庫連線失敗，無法查詢標案數量") from exc
        return int(row["total"])

    def fetch_tenders(
        self,
        filters: SearchFilter,
        *,
        sort: str,
        order: str,
        limit: int,
        offset: int,
    ) -> list[dict[str, Any]]:
        """查詢一頁標案；sort／order 必須是白名單內的值。"""
        where_sql, params = self._build_where(filters)
        sort_column = SORT_COLUMNS[sort]
        sort_order = SORT_ORDERS[order]
        params["limit"] = limit
        params["offset"] = offset

        # 空值一律排最後；最後用 tender_id 固定順序，分頁才不會重複或漏掉
        stmt = text(
            self._AWARD_AGG_CTE
            + f"""
            SELECT
                tc.tender_id      AS tender_id,
                tc.agency_code    AS agency_code,
                ag.agency_name    AS agency_name,
                tc.case_no        AS case_no,
                tc.title          AS title,
                tc.category_code  AS category,
                cat.category_name AS category_name,
                agg.budget_amount AS budget_amount,
                agg.announce_date AS announce_date,
                agg.award_date    AS award_date,
                agg.award_amount  AS award_amount
            FROM core.tender_case tc
            JOIN agg ON agg.tender_id = tc.tender_id
            JOIN core.agency ag ON ag.agency_code = tc.agency_code
            LEFT JOIN core.category cat ON cat.category_code = tc.category_code
            WHERE {where_sql}
            ORDER BY
                CASE WHEN {sort_column} IS NULL THEN 1 ELSE 0 END ASC,
                {sort_column} {sort_order},
                tc.tender_id ASC
            LIMIT :limit OFFSET :offset
            """
        ).bindparams(
            bindparam("date_from", type_=Date),
            bindparam("date_to", type_=Date),
        )
        try:
            rows = self._session.execute(stmt, params).mappings().all()
        except OperationalError as exc:
            raise DatabaseUnavailableError("資料庫連線失敗，無法查詢標案") from exc
        return [dict(r) for r in rows]

    def fetch_vendors(self, tender_ids: Sequence[str]) -> list[dict[str, Any]]:
        """一次查出多個標案的得標廠商（避免 N+1 查詢），依公告與順序排好。"""
        if not tender_ids:
            return []
        stmt = text(
            """
            SELECT
                a.tender_id        AS tender_id,
                av.vendor_ubn      AS vendor_ubn,
                v.vendor_name      AS vendor_name,
                av.vendor_name_raw AS vendor_name_raw
            FROM core.award a
            JOIN core.award_vendor av ON av.notice_no = a.notice_no
            JOIN core.vendor v ON v.vendor_ubn = av.vendor_ubn
            WHERE a.tender_id IN :tender_ids
            ORDER BY a.tender_id ASC, a.announce_date ASC, a.notice_no ASC, av.seq ASC
            """
        ).bindparams(bindparam("tender_ids", expanding=True))
        try:
            rows = self._session.execute(stmt, {"tender_ids": list(tender_ids)}).mappings().all()
        except OperationalError as exc:
            raise DatabaseUnavailableError("資料庫連線失敗，無法查詢得標廠商") from exc
        return [dict(r) for r in rows]

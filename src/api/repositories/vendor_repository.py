"""得標廠商資料存取層（對齊 db/schema.sql v2.2 core schema）。

商業與資料口徑（依據 db/DB設計說明.md 與 docs/api_contract.md）：
1. 僅查詢 core schema（vendor / award_vendor / award / tender_case / agency），
   符合 tender_api 最小權限原則且不存取個資欄位。
2. 排除佔位廠商 00000000（UNKNOWN），不列入廠商排行與統計。
3. 依 Mars 2026-12-09 決定 iii（同 core.v_vendor_award_stats）：
   廠商排行、得標總額、件數、平均決標率與前 3 大往來機關僅計算「單獨得標」（n_winners = 1），
   避免共同得標（多廠商共享同一決標總額）重複加總或捏造分攤比例。
4. 明細模式的 awards 清單列出該廠商於篩選區間內所有得標紀錄（含共同得標），供檢視完整得標歷程；
   每筆附 n_winners／is_joint，award_amount 為整案決標總額（共同得標不分攤），
   因此 awards 筆數與金額加總可能大於摘要的單獨得標統計。
6. 前 3 大往來機關依機關代碼分組，避免不同機關同名時被合併計算。
5. 年度篩選依 core.award.announce_date（NOT NULL 公告日期）執行區間過濾。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Sequence

from sqlalchemy import Date, bindparam, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from src.common.db import DatabaseUnavailableError

PLACEHOLDER_UBN = "00000000"


@dataclass(frozen=True)
class VendorFilter:
    """廠商查詢共用篩選條件。"""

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


class VendorRepository:
    """封裝 core schema 廠商統計與明細 SQL 查詢。"""

    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def _build_filter_clause(filters: VendorFilter) -> tuple[str, dict[str, Any]]:
        clauses = [
            "a.announce_date >= :date_from",
            "a.announce_date <= :date_to",
        ]
        params: dict[str, Any] = {
            "date_from": filters.date_from,
            "date_to": filters.date_to,
            "placeholder_ubn": PLACEHOLDER_UBN,
        }
        if filters.agency:
            clauses.append("tc.agency_code = :agency")
            params["agency"] = filters.agency
        if filters.category:
            clauses.append("tc.category_code = :category")
            params["category"] = filters.category
        return " AND ".join(clauses), params

    def fetch_top_vendors(self, filters: VendorFilter, top: int) -> list[dict[str, Any]]:
        """排行模式：依單獨得標總金額回傳前 N 名廠商統計。"""
        where_sql, params = self._build_filter_clause(filters)
        params["top"] = top

        stmt = text(
            f"""
            WITH winner_count AS (
                SELECT notice_no, COUNT(*) AS n_winners
                FROM core.award_vendor
                GROUP BY notice_no
            ),
            solo_awards AS (
                SELECT
                    av.vendor_ubn,
                    a.notice_no,
                    a.award_amount,
                    a.budget_amount
                FROM core.award_vendor av
                JOIN winner_count wc ON wc.notice_no = av.notice_no
                JOIN core.award a ON a.notice_no = av.notice_no
                JOIN core.tender_case tc ON tc.tender_id = a.tender_id
                WHERE av.vendor_ubn <> :placeholder_ubn
                  AND wc.n_winners = 1
                  AND {where_sql}
            )
            SELECT
                v.vendor_ubn AS tax_id,
                v.vendor_name AS name,
                v.gcis_status AS company_status,
                v.capital_amount AS capital_amount,
                COUNT(sa.vendor_ubn) AS award_count,
                COALESCE(SUM(sa.award_amount), 0) AS award_total,
                AVG(
                    CASE
                        WHEN sa.budget_amount IS NOT NULL
                         AND sa.budget_amount > 0
                         AND sa.award_amount IS NOT NULL
                         AND sa.award_amount >= 0
                         AND NOT EXISTS (
                             SELECT 1
                             FROM core.award_flag af
                             WHERE af.notice_no = sa.notice_no
                               AND af.flag_code = 'over_budget_5x'
                         )
                        THEN (sa.award_amount * 1.0) / sa.budget_amount
                        ELSE NULL
                    END
                ) AS avg_award_rate
            FROM solo_awards sa
            JOIN core.vendor v ON v.vendor_ubn = sa.vendor_ubn
            GROUP BY v.vendor_ubn, v.vendor_name, v.gcis_status, v.capital_amount
            ORDER BY award_total DESC, award_count DESC, v.vendor_ubn ASC
            LIMIT :top
            """
        ).bindparams(
            bindparam("date_from", type_=Date),
            bindparam("date_to", type_=Date),
        )
        try:
            rows = self._session.execute(stmt, params).mappings().all()
        except OperationalError as exc:
            raise DatabaseUnavailableError("資料庫連線失敗，無法查詢廠商排行") from exc
        return [dict(r) for r in rows]

    def fetch_vendors_by_tax_ids(
        self,
        tax_ids: Sequence[str],
        filters: VendorFilter,
    ) -> list[dict[str, Any]]:
        """比較／明細模式：查詢指定統編的廠商基本資料與區間單獨得標統計。"""
        clean_ids = [t for t in tax_ids if t and t != PLACEHOLDER_UBN]
        if not clean_ids:
            return []

        where_sql, params = self._build_filter_clause(filters)
        params["tax_ids"] = list(clean_ids)

        stmt = text(
            f"""
            WITH winner_count AS (
                SELECT notice_no, COUNT(*) AS n_winners
                FROM core.award_vendor
                GROUP BY notice_no
            ),
            solo_awards AS (
                SELECT
                    av.vendor_ubn,
                    a.notice_no,
                    a.award_amount,
                    a.budget_amount
                FROM core.award_vendor av
                JOIN winner_count wc ON wc.notice_no = av.notice_no
                JOIN core.award a ON a.notice_no = av.notice_no
                JOIN core.tender_case tc ON tc.tender_id = a.tender_id
                WHERE av.vendor_ubn IN :tax_ids
                  AND av.vendor_ubn <> :placeholder_ubn
                  AND wc.n_winners = 1
                  AND {where_sql}
            )
            SELECT
                v.vendor_ubn AS tax_id,
                v.vendor_name AS name,
                v.gcis_status AS company_status,
                v.capital_amount AS capital_amount,
                COUNT(sa.vendor_ubn) AS award_count,
                COALESCE(SUM(sa.award_amount), 0) AS award_total,
                AVG(
                    CASE
                        WHEN sa.budget_amount IS NOT NULL
                         AND sa.budget_amount > 0
                         AND sa.award_amount IS NOT NULL
                         AND sa.award_amount >= 0
                         AND NOT EXISTS (
                             SELECT 1
                             FROM core.award_flag af
                             WHERE af.notice_no = sa.notice_no
                               AND af.flag_code = 'over_budget_5x'
                         )
                        THEN (sa.award_amount * 1.0) / sa.budget_amount
                        ELSE NULL
                    END
                ) AS avg_award_rate
            FROM core.vendor v
            LEFT JOIN solo_awards sa ON sa.vendor_ubn = v.vendor_ubn
            WHERE v.vendor_ubn IN :tax_ids
              AND v.vendor_ubn <> :placeholder_ubn
            GROUP BY v.vendor_ubn, v.vendor_name, v.gcis_status, v.capital_amount
            """
        ).bindparams(
            bindparam("tax_ids", expanding=True),
            bindparam("date_from", type_=Date),
            bindparam("date_to", type_=Date),
        )

        try:
            rows = self._session.execute(stmt, params).mappings().all()
        except OperationalError as exc:
            raise DatabaseUnavailableError("資料庫連線失敗，無法查詢廠商資料") from exc
        return [dict(r) for r in rows]

    def fetch_top_agencies_for_vendors(
        self,
        tax_ids: Sequence[str],
        filters: VendorFilter,
        *,
        limit_per_vendor: int = 3,
    ) -> dict[str, list[dict[str, Any]]]:
        """批次查詢多家廠商各自的前 N 大往來機關（避免 N+1 查詢）。"""
        clean_ids = [t for t in tax_ids if t and t != PLACEHOLDER_UBN]
        if not clean_ids:
            return {}

        where_sql, params = self._build_filter_clause(filters)
        params["tax_ids"] = list(clean_ids)
        params["limit_per_vendor"] = limit_per_vendor

        stmt = text(
            f"""
            WITH winner_count AS (
                SELECT notice_no, COUNT(*) AS n_winners
                FROM core.award_vendor
                GROUP BY notice_no
            ),
            agency_stats AS (
                SELECT
                    av.vendor_ubn AS tax_id,
                    ag.agency_code AS agency_code,
                    ag.agency_name AS agency_name,
                    COUNT(*) AS award_count,
                    COALESCE(SUM(a.award_amount), 0) AS award_total
                FROM core.award_vendor av
                JOIN winner_count wc ON wc.notice_no = av.notice_no
                JOIN core.award a ON a.notice_no = av.notice_no
                JOIN core.tender_case tc ON tc.tender_id = a.tender_id
                JOIN core.agency ag ON ag.agency_code = tc.agency_code
                WHERE av.vendor_ubn IN :tax_ids
                  AND av.vendor_ubn <> :placeholder_ubn
                  AND wc.n_winners = 1
                  AND {where_sql}
                GROUP BY av.vendor_ubn, ag.agency_code, ag.agency_name
            ),
            ranked AS (
                SELECT
                    tax_id,
                    agency_code,
                    agency_name,
                    award_count,
                    award_total,
                    ROW_NUMBER() OVER (
                        PARTITION BY tax_id
                        ORDER BY award_total DESC, award_count DESC, agency_name ASC, agency_code ASC
                    ) AS rn
                FROM agency_stats
            )
            SELECT tax_id, agency_name, award_count, award_total
            FROM ranked
            WHERE rn <= :limit_per_vendor
            ORDER BY tax_id ASC, rn ASC
            """
        ).bindparams(
            bindparam("tax_ids", expanding=True),
            bindparam("date_from", type_=Date),
            bindparam("date_to", type_=Date),
        )

        try:
            rows = self._session.execute(stmt, params).mappings().all()
        except OperationalError as exc:
            raise DatabaseUnavailableError("資料庫連線失敗，無法查詢往來機關排行") from exc

        grouped: dict[str, list[dict[str, Any]]] = {tid: [] for tid in clean_ids}
        for row in rows:
            tid = str(row["tax_id"]).strip()
            grouped.setdefault(tid, []).append(
                {
                    "agency_name": row["agency_name"],
                    "award_count": int(row["award_count"]),
                    "award_total": row["award_total"],
                }
            )
        return grouped

    def fetch_vendor_awards(
        self,
        tax_id: str,
        filters: VendorFilter,
    ) -> list[dict[str, Any]]:
        """明細模式：查詢單一廠商於篩選區間內的得標案件明細。"""
        where_sql, params = self._build_filter_clause(filters)
        params["tax_id"] = tax_id

        stmt = text(
            f"""
            WITH winner_count AS (
                SELECT notice_no, COUNT(*) AS n_winners
                FROM core.award_vendor
                GROUP BY notice_no
            )
            SELECT
                tc.tender_id AS tender_id,
                tc.case_no AS case_no,
                tc.title AS title,
                ag.agency_name AS agency_name,
                a.award_date AS award_date,
                a.award_amount AS award_amount,
                wc.n_winners AS n_winners
            FROM core.award_vendor av
            JOIN winner_count wc ON wc.notice_no = av.notice_no
            JOIN core.award a ON a.notice_no = av.notice_no
            JOIN core.tender_case tc ON tc.tender_id = a.tender_id
            JOIN core.agency ag ON ag.agency_code = tc.agency_code
            WHERE av.vendor_ubn = :tax_id
              AND av.vendor_ubn <> :placeholder_ubn
              AND {where_sql}
            ORDER BY
                CASE WHEN a.award_date IS NULL THEN 1 ELSE 0 END ASC,
                a.award_date DESC,
                a.announce_date DESC,
                a.notice_no DESC
            """
        ).bindparams(
            bindparam("date_from", type_=Date),
            bindparam("date_to", type_=Date),
        )
        try:
            rows = self._session.execute(stmt, params).mappings().all()
        except OperationalError as exc:
            raise DatabaseUnavailableError("資料庫連線失敗，無法查詢廠商得標明細") from exc
        return [dict(r) for r in rows]

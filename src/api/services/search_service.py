"""標案搜尋服務層（WBS 5.1，對齊 docs/api_contract.md 第 2 節）。"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from src.api.repositories.search_repository import (
    PLACEHOLDER_NAME,
    PLACEHOLDER_UBN,
    SORT_COLUMNS,
    SORT_ORDERS,
    SearchFilter,
    SearchRepository,
)
from src.api.schemas.search import SearchItem, SearchResponse, SearchVendorItem
from src.api.services.vendor_service import format_amount, format_date

# ---------------------------------------------------------------------------
# 設定
# ---------------------------------------------------------------------------

# 契約定義的三種狀態
STATUS_VALUES = ("open", "awarded", "failed")

# 目前資料庫只有決標資料，所有標案都是 awarded（契約第 6 節待決事項 6）
STATUS_AVAILABLE = "awarded"


class SearchValidationError(ValueError):
    """查詢參數組合不合理（對應 HTTP 400）。"""


def compute_award_rate(award_amount: Any, budget_amount: Any) -> float | None:
    """決標率 = 決標金額 / 預算，取小數 3 位。
    預算為 null 或 <= 0、或決標金額為負值（更正／減價公告）時回傳 null，避免出現無意義的比率。"""
    if award_amount is None:
        return None
    if budget_amount is None:
        return None
    budget = Decimal(str(budget_amount))
    if budget <= 0:
        return None
    award = Decimal(str(award_amount))
    if award < 0:
        return None
    rate = award / budget
    return float(rate.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))


def build_vendor_map(vendor_rows: list[dict[str, Any]]) -> dict[str, list[SearchVendorItem]]:
    """把廠商列依標案分組；同一標案同一廠商只列一次（分批決標會重複出現）。"""
    vendor_map: dict[str, list[SearchVendorItem]] = {}
    seen: set[tuple[str, str, str]] = set()
    for row in vendor_rows:
        tender_id = str(row["tender_id"])
        ubn = str(row["vendor_ubn"]).strip()

        # 佔位廠商：依契約第 1 節回傳 tax_id="00000000"、name="UNKNOWN"
        if ubn == PLACEHOLDER_UBN:
            tax_id = PLACEHOLDER_UBN
            name = PLACEHOLDER_NAME
        else:
            tax_id = ubn
            name = str(row["vendor_name"])

        key = (tender_id, tax_id, name)
        if key in seen:
            continue
        seen.add(key)
        vendor_map.setdefault(tender_id, []).append(SearchVendorItem(tax_id=tax_id, name=name))
    return vendor_map


class SearchService:
    """整合 SearchRepository 與契約規則。"""

    def __init__(self, repository: SearchRepository) -> None:
        self._repo = repository

    def search(
        self,
        filters: SearchFilter,
        *,
        status: str | None,
        sort: str,
        order: str,
        page: int,
        page_size: int,
    ) -> SearchResponse:
        # 參數檢查（型別錯誤由 FastAPI 回 422，這裡只管組合是否合理）
        if filters.year_from > filters.year_to:
            raise SearchValidationError("year_from 不可大於 year_to")
        if filters.budget_min is not None and filters.budget_max is not None:
            if filters.budget_min > filters.budget_max:
                raise SearchValidationError("budget_min 不可大於 budget_max")
        if sort not in SORT_COLUMNS:
            raise SearchValidationError(f"sort 只能是 {', '.join(SORT_COLUMNS)}")
        if order not in SORT_ORDERS:
            raise SearchValidationError("order 只能是 asc 或 desc")
        if status is not None and status not in STATUS_VALUES:
            raise SearchValidationError(f"status 只能是 {', '.join(STATUS_VALUES)}")

        # open／failed 目前沒有資料，直接回空結果，不查資料庫
        if status is not None and status != STATUS_AVAILABLE:
            return SearchResponse(items=[], total=0, page=page, page_size=page_size)

        total = self._repo.count_tenders(filters)
        offset = (page - 1) * page_size
        if total == 0 or offset >= total:
            return SearchResponse(items=[], total=total, page=page, page_size=page_size)

        rows = self._repo.fetch_tenders(
            filters,
            sort=sort,
            order=order,
            limit=page_size,
            offset=offset,
        )
        tender_ids = [str(r["tender_id"]) for r in rows]
        vendor_map = build_vendor_map(self._repo.fetch_vendors(tender_ids))

        items = []
        for row in rows:
            tender_id = str(row["tender_id"])
            items.append(
                SearchItem(
                    tender_id=tender_id,
                    agency_code=str(row["agency_code"]),
                    agency_name=str(row["agency_name"]),
                    case_no=str(row["case_no"]),
                    title=str(row["title"]),
                    category=str(row["category"]),
                    category_name=row["category_name"],
                    budget_amount=format_amount(row["budget_amount"]),
                    announce_date=format_date(row["announce_date"]),
                    status=STATUS_AVAILABLE,
                    award_date=format_date(row["award_date"]),
                    award_amount=format_amount(row["award_amount"]),
                    award_rate=compute_award_rate(row["award_amount"], row["budget_amount"]),
                    vendors=vendor_map.get(tender_id, []),
                )
            )
        return SearchResponse(items=items, total=total, page=page, page_size=page_size)

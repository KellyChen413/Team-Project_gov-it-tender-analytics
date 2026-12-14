"""得標廠商服務層（實作排行、比較、明細三種模式與契約驗證規則）。"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from src.api.repositories.vendor_repository import (
    PLACEHOLDER_UBN,
    VendorFilter,
    VendorRepository,
)
from src.api.schemas.vendor import TopAgencyItem, VendorAwardItem, VendorDetail, VendorSummary

TAX_ID_PATTERN = re.compile(r"^[0-9]{8}$")
MAX_COMPARE_VENDORS = 5
TOP_AGENCIES_LIMIT = 3


class VendorValidationError(ValueError):
    """查詢參數組合或格式不合法（對應 HTTP 400）。"""


class VendorNotFoundError(LookupError):
    """明細模式查無指定統編（對應 HTTP 404）。"""


def format_amount(value: Any, *, allow_none: bool = True) -> int | float | None:
    """將 Decimal／數字轉為乾淨的 JSON 數值（整數無小數點，非整數保留 2 位）。"""
    if value is None:
        return None if allow_none else 0
    dec = Decimal(str(value))
    if dec == dec.to_integral_value():
        return int(dec)
    return float(dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def format_rate(value: Any) -> float | None:
    """決標率依 API 契約取小數 3 位；無資料回傳 None。"""
    if value is None:
        return None
    dec = Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    return float(dec)


def format_date(value: Any) -> str | None:
    """日期統一格式化為 YYYY-MM-DD。"""
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m-%d")
    text_val = str(value).strip()
    return text_val[:10] if text_val else None


def validate_year_range(year_from: int, year_to: int) -> None:
    if year_from > year_to:
        raise VendorValidationError("year_from 不可大於 year_to")


def parse_tax_id(raw: str) -> str:
    cleaned = raw.strip()
    if not TAX_ID_PATTERN.match(cleaned):
        raise VendorValidationError(f"統編格式錯誤（須為 8 碼數字）：{cleaned!r}")
    return cleaned


def parse_tax_ids(raw: str) -> list[str]:
    tokens = [part.strip() for part in raw.split(",") if part.strip()]
    if not tokens:
        raise VendorValidationError("tax_ids 至少須提供 1 個有效統編")
    if len(tokens) > MAX_COMPARE_VENDORS:
        raise VendorValidationError(f"tax_ids 最多同時比較 {MAX_COMPARE_VENDORS} 家廠商")
    deduped: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        valid = parse_tax_id(token)
        if valid not in seen:
            seen.add(valid)
            deduped.append(valid)
    return deduped


class VendorService:
    """整合 VendorRepository 與 docs/api_contract.md 第 4 節商業邏輯。"""

    def __init__(self, repository: VendorRepository) -> None:
        self._repo = repository

    @staticmethod
    def _build_summary(
        row: dict[str, Any],
        top_agencies_rows: list[dict[str, Any]],
    ) -> VendorSummary:
        agencies = [
            TopAgencyItem(
                agency_name=str(ag["agency_name"]),
                award_count=int(ag["award_count"]),
                award_total=format_amount(ag["award_total"], allow_none=False) or 0,
            )
            for ag in top_agencies_rows
        ]
        return VendorSummary(
            tax_id=str(row["tax_id"]).strip(),
            name=str(row["name"]),
            company_status=row["company_status"],
            capital_amount=format_amount(row["capital_amount"], allow_none=True),
            award_count=int(row["award_count"] or 0),
            award_total=format_amount(row["award_total"], allow_none=False) or 0,
            avg_award_rate=format_rate(row["avg_award_rate"]),
            top_agencies=agencies,
        )

    def get_top_vendors(self, filters: VendorFilter, top: int = 10) -> list[VendorSummary]:
        """排行模式：依單獨得標總額排序前 N 名（自動排除 00000000）。"""
        validate_year_range(filters.year_from, filters.year_to)
        rows = self._repo.fetch_top_vendors(filters, top=top)
        if not rows:
            return []

        tax_ids = [str(r["tax_id"]).strip() for r in rows]
        agencies_map = self._repo.fetch_top_agencies_for_vendors(
            tax_ids,
            filters,
            limit_per_vendor=TOP_AGENCIES_LIMIT,
        )
        return [
            self._build_summary(row, agencies_map.get(str(row["tax_id"]).strip(), []))
            for row in rows
        ]

    def compare_vendors(
        self,
        tax_ids_raw: str,
        filters: VendorFilter,
    ) -> list[VendorSummary]:
        """比較模式：依參數順序回傳 1–5 家指定廠商統計。"""
        validate_year_range(filters.year_from, filters.year_to)
        tax_ids = parse_tax_ids(tax_ids_raw)

        rows = self._repo.fetch_vendors_by_tax_ids(tax_ids, filters)
        row_by_id = {str(r["tax_id"]).strip(): r for r in rows}
        if not row_by_id:
            return []

        agencies_map = self._repo.fetch_top_agencies_for_vendors(
            list(row_by_id.keys()),
            filters,
            limit_per_vendor=TOP_AGENCIES_LIMIT,
        )
        # 依呼叫端傳入順序輸出（對齊 docs/api_contract.md「順序同參數」）
        return [
            self._build_summary(row_by_id[tid], agencies_map.get(tid, []))
            for tid in tax_ids
            if tid in row_by_id
        ]

    def get_vendor_detail(self, tax_id_raw: str, filters: VendorFilter) -> VendorDetail:
        """明細模式：回傳單一廠商摘要與符合條件之得標案件列表。"""
        validate_year_range(filters.year_from, filters.year_to)
        tax_id = parse_tax_id(tax_id_raw)
        if tax_id == PLACEHOLDER_UBN:
            raise VendorNotFoundError(f"找不到統編 {tax_id} 的廠商資料（佔位廠商不提供明細）")

        rows = self._repo.fetch_vendors_by_tax_ids([tax_id], filters)
        if not rows:
            raise VendorNotFoundError(f"找不到統編 {tax_id} 的廠商資料")

        agencies_map = self._repo.fetch_top_agencies_for_vendors(
            [tax_id],
            filters,
            limit_per_vendor=TOP_AGENCIES_LIMIT,
        )
        summary = self._build_summary(rows[0], agencies_map.get(tax_id, []))

        award_rows = self._repo.fetch_vendor_awards(tax_id, filters)
        awards = [
            VendorAwardItem(
                tender_id=str(item["tender_id"]),
                case_no=str(item["case_no"]),
                title=str(item["title"]),
                agency_name=str(item["agency_name"]),
                award_date=format_date(item["award_date"]),
                award_amount=format_amount(item["award_amount"], allow_none=True),
                n_winners=int(item["n_winners"]),
                is_joint=int(item["n_winners"]) > 1,
            )
            for item in award_rows
        ]
        return VendorDetail(**summary.model_dump(), awards=awards)

    def query_vendor(
        self,
        *,
        tax_id: str | None,
        tax_ids: str | None,
        top: int,
        filters: VendorFilter,
    ) -> list[VendorSummary] | VendorDetail:
        """統一分派三種查詢模式（排行／比較／明細）。"""
        has_single = tax_id is not None and tax_id.strip() != ""
        has_multi = tax_ids is not None

        if has_single and has_multi:
            raise VendorValidationError("tax_id 與 tax_ids 不可同時指定")

        if has_single:
            assert tax_id is not None
            return self.get_vendor_detail(tax_id, filters)

        if has_multi:
            assert tax_ids is not None
            return self.compare_vendors(tax_ids, filters)

        return self.get_top_vendors(filters, top=top)

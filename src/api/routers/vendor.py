"""GET /tender/vendor 路由（WBS 5.3 / Issue #37，對齊 docs/api_contract.md 第 4 節）。"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.api.repositories.vendor_repository import VendorFilter, VendorRepository
from src.api.schemas.vendor import VendorDetail, VendorSummary
from src.api.services.vendor_service import (
    VendorNotFoundError,
    VendorService,
    VendorValidationError,
)
from src.common.db import get_db

router = APIRouter(prefix="/tender", tags=["vendor"])


@router.get(
    "/vendor",
    response_model=list[VendorSummary] | VendorDetail,
    summary="得標廠商查詢（排行／比較／明細）",
    description=(
        "三種模式擇一：\n"
        "1. 排行模式：不給 tax_id 與 tax_ids，依單獨得標總額回傳前 top 名（排除佔位廠商 00000000）。\n"
        "2. 比較模式：給定 tax_ids（逗號分隔 1–5 個 8 碼統編），依參數順序回傳廠商統計陣列。\n"
        "3. 明細模式：給定 tax_id（單一 8 碼統編），回傳單一廠商物件並附帶 awards 得標明細。"
    ),
    responses={
        400: {"description": "參數組合不合理或統編格式錯誤"},
        404: {"description": "明細模式統編不存在"},
        503: {"description": "資料庫無法連線"},
    },
)
def get_vendor(
    tax_id: str | None = Query(
        default=None,
        description="明細模式：單一廠商 8 碼統編（不可與 tax_ids 同時指定）",
        examples=["12345678"],
    ),
    tax_ids: str | None = Query(
        default=None,
        description="比較模式：逗號分隔 1–5 個 8 碼統編（不可與 tax_id 同時指定）",
        examples=["12345678,23456789"],
    ),
    top: int = Query(
        default=10,
        ge=1,
        le=100,
        description="排行模式：取前 N 名（預設 10，上限 100）",
    ),
    year_from: int = Query(
        default=2024,
        ge=1990,
        le=2100,
        description="公告年度起點（西元年，預設 2024）",
    ),
    year_to: int | None = Query(
        default=None,
        ge=1990,
        le=2100,
        description="公告年度終點（西元年，預設今年）",
    ),
    agency: str | None = Query(
        default=None,
        description="機關代碼篩選（例：3.79.1）",
    ),
    category: str | None = Query(
        default=None,
        description="標的分類代碼篩選（例：842、843，供 Dashboard 連動篩選使用）",
    ),
    db: Session = Depends(get_db),
) -> list[VendorSummary] | VendorDetail:
    effective_year_to = year_to if year_to is not None else date.today().year
    filters = VendorFilter(
        year_from=year_from,
        year_to=effective_year_to,
        agency=agency.strip() if agency and agency.strip() else None,
        category=category.strip() if category and category.strip() else None,
    )
    service = VendorService(VendorRepository(db))
    try:
        return service.query_vendor(
            tax_id=tax_id,
            tax_ids=tax_ids,
            top=top,
            filters=filters,
        )
    except VendorValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except VendorNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

"""GET /tender/search 路由（WBS 5.1 / Issue #35，對齊 docs/api_contract.md 第 2 節）。"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.api.repositories.search_repository import SearchFilter, SearchRepository
from src.api.schemas.search import SearchResponse
from src.api.services.search_service import SearchService, SearchValidationError
from src.common.db import get_db

# ---------------------------------------------------------------------------
# 設定
# ---------------------------------------------------------------------------

DEFAULT_YEAR_FROM = 2024
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

router = APIRouter(prefix="/tender", tags=["search"])


def clean_text(value: str | None) -> str | None:
    """去掉前後空白；空字串視為沒給。"""
    if value is None:
        return None
    stripped = value.strip()
    if stripped == "":
        return None
    return stripped


@router.get(
    "/search",
    response_model=SearchResponse,
    summary="標案搜尋（篩選、分頁、排序）",
    description=(
        "一筆結果為一個標案。分批決標的標案合併成一筆：金額與預算為各批加總，"
        "公告日期取最早一批、決標日期取最晚一批。年度篩選依決標公告日期。"
        "目前只有決標資料，status=open 或 failed 會回傳空結果。"
    ),
    responses={
        400: {"description": "參數組合不合理（例如 year_from > year_to）"},
        503: {"description": "資料庫無法連線"},
    },
)
def search_tenders(
    keyword: str | None = Query(default=None, description="標案名稱關鍵字（模糊比對，不分大小寫）"),
    agency: str | None = Query(default=None, description="機關代碼，例如 3.79.1"),
    category: str | None = Query(default=None, description="標的分類代碼，例如 843"),
    year_from: int = Query(default=DEFAULT_YEAR_FROM, ge=1990, le=2100, description="公告年度起點（西元年）"),
    year_to: int | None = Query(default=None, ge=1990, le=2100, description="公告年度終點（西元年，預設今年）"),
    budget_min: int | None = Query(default=None, ge=0, description="預算下限（元）"),
    budget_max: int | None = Query(default=None, ge=0, description="預算上限（元）"),
    status: Literal["open", "awarded", "failed"] | None = Query(default=None, description="標案狀態"),
    sort: Literal["announce_date", "budget_amount", "award_amount"] = Query(
        default="announce_date",
        description="排序欄位",
    ),
    order: Literal["desc", "asc"] = Query(default="desc", description="排序方向"),
    page: int = Query(default=1, ge=1, description="頁數，從 1 開始"),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE, description="每頁筆數，上限 100"),
    db: Session = Depends(get_db),
) -> SearchResponse:
    # 沒給 year_to 就用今年
    effective_year_to = year_to
    if effective_year_to is None:
        effective_year_to = date.today().year

    filters = SearchFilter(
        year_from=year_from,
        year_to=effective_year_to,
        keyword=clean_text(keyword),
        agency=clean_text(agency),
        category=clean_text(category),
        budget_min=budget_min,
        budget_max=budget_max,
    )
    service = SearchService(SearchRepository(db))
    try:
        return service.search(
            filters,
            status=status,
            sort=sort,
            order=order,
            page=page,
            page_size=page_size,
        )
    except SearchValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

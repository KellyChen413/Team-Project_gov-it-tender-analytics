"""GET /tender/trend 路由（WBS 5.2 / Issue #36，對齊 docs/api_contract.md 第 3 節）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.api.repositories.trend_repository import TrendRepository
from src.api.schemas.trend import (
    TrendGranularity,
    TrendGroupBy,
    TrendGroupItem,
    TrendPeriodItem,
)
from src.api.services.trend_service import TrendService, TrendValidationError
from src.common.db import get_db

router = APIRouter(prefix="/tender", tags=["trend"])


@router.get(
    "/trend",
    response_model=list[TrendPeriodItem] | list[TrendGroupItem],
    summary="採購趨勢統計（時間序列／機關分組／標的分類分組）",
    description=(
        "依指定時間粒度或分組方式彙整政府資訊服務標案件數、預算總額、決標金額與平均決標率：\n"
        "1. `group_by=none`（預設）：依 `granularity`（`month` / `quarter` / `year`）回傳時間序列。\n"
        "2. `group_by=agency`：依機關分組，按決標總額由高到低回傳前 `top` 名。\n"
        "3. `group_by=category`：依標的分類（84 / 841–849）分組，按決標總額由高到低回傳前 `top` 名。"
    ),
    responses={
        400: {"description": "參數組合不合理（例如 year_from > year_to）"},
        422: {"description": "參數型別或值域錯誤"},
        503: {"description": "資料庫無法連線"},
    },
)
def get_trend(
    granularity: TrendGranularity = Query(
        default="month",
        description="時間粒度：month（預設）、quarter、year（僅於 group_by=none 時生效）",
        examples=["month"],
    ),
    group_by: TrendGroupBy = Query(
        default="none",
        description="分組方式：none（時間序列）、agency（機關排行）、category（標的分類排行）",
        examples=["none"],
    ),
    year_from: int | None = Query(
        default=None,
        ge=2000,
        le=2100,
        description="起始西元年（預設 2024）",
        examples=[2024],
    ),
    year_to: int | None = Query(
        default=None,
        ge=2000,
        le=2100,
        description="結束西元年（預設今年）",
        examples=[2026],
    ),
    agency: str | None = Query(
        default=None,
        description="篩選特定機關代碼（例如 3.79.1）",
        examples=["3.79.1"],
    ),
    category: str | None = Query(
        default=None,
        description="篩選特定標的分類代碼（例如 842、843）",
        examples=["842"],
    ),
    top: int = Query(
        default=10,
        ge=1,
        le=100,
        description="group_by 不為 none 時取前 N 名（預設 10，上限 100）",
        examples=[10],
    ),
    db: Session = Depends(get_db),
) -> list[TrendPeriodItem] | list[TrendGroupItem]:
    service = TrendService(TrendRepository(db))
    try:
        return service.get_trend(
            granularity=granularity,
            group_by=group_by,
            year_from=year_from,
            year_to=year_to,
            agency=agency,
            category=category,
            top=top,
        )
    except TrendValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

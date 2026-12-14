"""GET /health 資料庫連線與 Failover 目標健康檢查路由（對齊 docs/api_contract.md 第 5 節）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from src.api.schemas.vendor import HealthResponse
from src.common.db import check_db_health, get_db

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="服務與資料庫健康檢查",
    responses={503: {"description": "資料庫無法連線"}},
)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    ok, db_target = check_db_health(db)
    if not ok:
        raise HTTPException(
            status_code=503,
            detail=f"資料庫無法連線（database={db_target}）",
        )
    return HealthResponse(status="ok", database=db_target)

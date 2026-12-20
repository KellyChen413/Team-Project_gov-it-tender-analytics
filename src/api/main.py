"""FastAPI 應用程式進入點（uvicorn src.api.main:app --reload）。

路由註冊順序規範（docs/api_contract.md 第 5 節）：
- /tender/search（Mars · 5.1）、/tender/trend（Tim · 5.2）、/tender/vendor（Kelly · 5.3）
  皆須宣告於任何 /tender/{tender_id} 動態路由之前，避免路徑參數誤攔截。
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.api.routers import health, search, trend, vendor
from src.common.db import DatabaseUnavailableError


def create_app() -> FastAPI:
    application = FastAPI(
        title="gov-it-tender-analytics API",
        version="1.0.0",
        description="政府資訊服務採購標案與商機分析系統 REST API（對齊 docs/api_contract.md）",
    )

    @application.exception_handler(DatabaseUnavailableError)
    async def handle_db_unavailable(
        _request: Request,
        exc: DatabaseUnavailableError,
    ) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    application.include_router(health.router)
    # 5.1 /tender/search（Mars）：須在任何 /tender/{tender_id} 動態路由之前
    application.include_router(search.router)
    application.include_router(trend.router)
    application.include_router(vendor.router)
    return application


app = create_app()

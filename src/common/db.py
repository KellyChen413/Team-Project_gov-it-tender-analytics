"""SQLAlchemy Engine／Session 工廠與 FastAPI 資料庫相依注入。

設計重點：
- API 層一律使用唯讀帳號（tender_api）連線至 DB_TARGET 指定的資料庫（primary | backup）。
- 資料庫未設定或連線失敗時統一拋出 DatabaseUnavailableError，由 API 層轉為 HTTP 503。
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from src.common.config import Settings, load_settings, mask_db_url


class DatabaseUnavailableError(RuntimeError):
    """資料庫未設定或無法連線時拋出，對應 API HTTP 503。"""


_cached_url: str | None = None
_cached_engine: Engine | None = None
_cached_session_factory: sessionmaker[Session] | None = None


def create_db_engine(db_url: str) -> Engine:
    """建立 SQLAlchemy 2.0 Engine（自動依 PostgreSQL / SQLite 調整參數）。"""
    if not db_url:
        raise DatabaseUnavailableError("尚未設定資料庫連線字串（PRIMARY_DB_URL / BACKUP_DB_URL）")

    kwargs: dict[str, Any] = {"future": True}
    if db_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_pre_ping"] = True
        kwargs["pool_size"] = 5
        kwargs["max_overflow"] = 10

    try:
        return create_engine(db_url, **kwargs)
    except Exception as exc:  # pragma: no cover - 驅動載入異常
        raise DatabaseUnavailableError(
            f"建立資料庫連線失敗（{mask_db_url(db_url)}）：{exc}"
        ) from exc


def reset_engine_cache() -> None:
    """清除快取的 Engine 與 Session 工廠（供切換 DB_TARGET 或測試使用）。"""
    global _cached_url, _cached_engine, _cached_session_factory
    if _cached_engine is not None:
        _cached_engine.dispose()
    _cached_url = None
    _cached_engine = None
    _cached_session_factory = None


def get_session_factory(settings: Settings | None = None) -> sessionmaker[Session]:
    """取得對應目前設定的 Session 工廠。"""
    global _cached_url, _cached_engine, _cached_session_factory
    cfg = settings or load_settings()
    url = cfg.active_db_url
    if not url:
        raise DatabaseUnavailableError(
            f"尚未設定目標資料庫（{cfg.db_target}）的連線字串"
        )

    if _cached_engine is None or _cached_url != url or _cached_session_factory is None:
        reset_engine_cache()
        _cached_engine = create_db_engine(url)
        _cached_url = url
        _cached_session_factory = sessionmaker(
            bind=_cached_engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )

    return _cached_session_factory


def get_db() -> Generator[Session, None, None]:
    """FastAPI Depends 用的資料庫 Session 產生器。"""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    except OperationalError as exc:
        raise DatabaseUnavailableError("資料庫連線失敗，請稍後再試") from exc
    finally:
        session.close()


def check_db_health(session: Session) -> tuple[bool, str]:
    """執行輕量 SELECT 1 檢查目前目標資料庫是否可連線。"""
    settings = load_settings()
    try:
        session.execute(text("SELECT 1"))
        return True, settings.db_target
    except SQLAlchemyError:
        return False, settings.db_target

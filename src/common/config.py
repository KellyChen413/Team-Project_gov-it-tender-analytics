"""應用程式設定與資料庫連線字串解析（依 docs/SD-系統設計文件.md 第 12.1 節）。

設計重點：
- 優先讀取新版環境變數（DB_TARGET / PRIMARY_DB_URL / BACKUP_DB_URL），
  並向下相容舊版 .env.example 變數名（DB_ACTIVE / DB_PRIMARY_URL / DB_BACKUP_URL）。
- 自動處理 postgresql+psycopg:// 與 postgresql+psycopg2:// 驅動相容性，
  並提供 mask_db_url() 確保日誌與錯誤訊息不洩漏密碼。
"""

from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass
from typing import Mapping
from urllib.parse import urlsplit, urlunsplit

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - python-dotenv 應已安裝，保留安全降級
    load_dotenv = None


VALID_DB_TARGETS = ("primary", "backup")

_dotenv_loaded = False


def _ensure_dotenv_loaded() -> None:
    """程序內只讀一次 .env（load_dotenv 預設不覆寫既有環境變數，重讀沒有效果）。"""
    global _dotenv_loaded
    if _dotenv_loaded:
        return
    if load_dotenv is not None:
        load_dotenv()
    _dotenv_loaded = True


def _module_available(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def normalize_sqlalchemy_url(url: str) -> str:
    """依本機已安裝之 PostgreSQL 驅動正規化 SQLAlchemy 連線字串。"""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""

    if cleaned.startswith("postgresql+psycopg://"):
        if not _module_available("psycopg") and _module_available("psycopg2"):
            return cleaned.replace("postgresql+psycopg://", "postgresql+psycopg2://", 1)
    elif cleaned.startswith("postgresql+psycopg2://"):
        if not _module_available("psycopg2") and _module_available("psycopg"):
            return cleaned.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    elif cleaned.startswith("postgresql://"):
        if not _module_available("psycopg2") and _module_available("psycopg"):
            return cleaned.replace("postgresql://", "postgresql+psycopg://", 1)

    return cleaned


def mask_db_url(url: str | None) -> str:
    """遮罩連線字串中的密碼，避免記錄於 log 或例外訊息。"""
    if not url:
        return "<unconfigured>"
    parts = urlsplit(url)
    if parts.password is None:
        return url
    host = parts.hostname or ""
    if parts.port is not None:
        host = f"{host}:{parts.port}"
    user = parts.username or ""
    netloc = f"{user}:***@{host}" if user else f"***@{host}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


@dataclass(frozen=True)
class Settings:
    """API 與共用資料庫連線設定。"""

    db_target: str
    primary_db_url: str
    backup_db_url: str

    @property
    def active_db_url(self) -> str:
        raw = self.backup_db_url if self.db_target == "backup" else self.primary_db_url
        return normalize_sqlalchemy_url(raw)


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """從環境變數讀取資料庫設定（第一次呼叫時載入 .env，之後不再重讀）。"""
    if env is None:
        _ensure_dotenv_loaded()
        source: Mapping[str, str] = os.environ
    else:
        source = env

    raw_target = (source.get("DB_TARGET") or source.get("DB_ACTIVE") or "primary").strip().lower()
    db_target = raw_target if raw_target in VALID_DB_TARGETS else "primary"

    primary_url = (source.get("PRIMARY_DB_URL") or source.get("DB_PRIMARY_URL") or "").strip()
    backup_url = (source.get("BACKUP_DB_URL") or source.get("DB_BACKUP_URL") or "").strip()

    return Settings(
        db_target=db_target,
        primary_db_url=primary_url,
        backup_db_url=backup_url,
    )

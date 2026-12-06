"""Extractor 基底類別與 RawRecord（對應 SD §10.1 類別圖）。"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Iterator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class RawRecord:
    """一筆原始紀錄，對應 staging 表的一列。"""
    source: str
    record_key: str
    payload: dict[str, Any]
    run_id: str = ""
    fetched_at: str = field(default_factory=utc_now_iso)
    # ok | not_found | failed | platform_error（用於執行摘要，不在 SD 欄位清單中）
    status: str = "ok"


class Extractor(ABC):
    source: str = ""

    @abstractmethod
    def extract(self, keys: Iterable[str]) -> Iterator[RawRecord]:
        """依輸入的鍵逐筆產生 RawRecord（邊收邊查）。"""
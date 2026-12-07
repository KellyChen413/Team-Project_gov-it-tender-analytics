"""經濟部商工行政資料擷取（Extractor），對應 SD §10.1 GcisCompanyExtractor。

負責：呼叫「公司登記基本資料」API、指數退避重試、偵測平臺錯誤訊息、
      產生 RawRecord（完整保留 API 回應）。
不負責：欄位清洗與入庫（見 etl/transformers/cleaning.py 與資料庫 loader）。
"""

import json
import time
import uuid
from typing import Iterable, Iterator, Optional, Tuple

import requests

from etl.extractors.base import Extractor, RawRecord

# 已測試成功的網址（注意是 /od/data/api/）
COMPANY_API = "https://data.gcis.nat.gov.tw/od/data/api/5F64D864-61CB-4D0D-8AD9-492047CC1EA6"
BUSINESS_API = None  # 商業登記（行號）備用 API：ID 尚未確認，確認後再填入
HEADERS = {"User-Agent": "Mozilla/5.0 (tender-analytics-student-project)"}
REQUEST_INTERVAL = 1.0   # 每次請求之間等待秒數
MAX_RETRIES = 3          # 失敗後最多重試次數
TIMEOUT = 10             # 秒
PLATFORM_ERROR_KEYWORDS = ["非授權介接之 IP", "資料庫維護中", "超出本日最大介接次數"]


class GcisCompanyExtractor(Extractor):
    source = "gcis"

    def __init__(self, run_id=None, api_url=COMPANY_API, interval=REQUEST_INTERVAL):
        self.run_id = run_id or uuid.uuid4().hex
        self.api_url = api_url
        self.interval = interval
        self.ingest_log = []

    def extract(self, keys: Iterable[str]) -> Iterator[RawRecord]:
        return self.extract_by_tax_ids(keys)

    def extract_by_tax_ids(self, tax_ids: Iterable[str]) -> Iterator[RawRecord]:
        """逐筆查詢統編；每查一筆就產生一筆結果，不必等全部統編到齊。"""
        for i, tax_id in enumerate(tax_ids):
            if i > 0:
                time.sleep(self.interval)
            yield self._fetch_one(tax_id)

    # ---------- 內部方法 ----------

    def _log(self, tax_id, level, message):
        """寫入記錄，欄位對應 ops.ingest_log。"""
        self.ingest_log.append({
            "run_id": self.run_id,
            "source": self.source,
            "log_type": "api_error",   # SD 尚未列出此類型，需補充
            "record_key": tax_id,
            "level": level,
            "reason": message,
        })

    def _call_api(self, tax_id):
        """呼叫 API 一次（不含重試）。"""
        params = {
            "$format": "json",
            "$filter": f"Business_Accounting_NO eq {tax_id}",
            "$skip": 0,
            "$top": 50,
        }
        r = requests.get(self.api_url, params=params, headers=HEADERS, timeout=TIMEOUT)
        return r.status_code, r.text

    def _request_with_retry(self, tax_id) -> Tuple[Optional[int], Optional[str]]:
        """網路錯誤、429、5xx 才重試，等待 1、2、4 秒。"""
        for attempt in range(MAX_RETRIES + 1):
            try:
                status, text = self._call_api(tax_id)
            except (requests.Timeout, requests.ConnectionError) as e:
                self._log(tax_id, "WARN", f"網路錯誤：{e}")
            else:
                if status != 429 and status < 500:
                    return status, text
                self._log(tax_id, "WARN", f"HTTP {status}，準備重試")

            if attempt < MAX_RETRIES:
                time.sleep(2 ** attempt)

        self._log(tax_id, "ERROR", "重試後仍失敗")
        return None, None

    def _parse(self, status, text, tax_id):
        """回傳 (狀態, 資料清單)。狀態為 ok / not_found / failed / platform_error。"""
        if status is None:
            return "failed", []

        if status != 200:
            self._log(tax_id, "ERROR", f"HTTP {status}")
            return "failed", []

        # 查無公司資料時（如商號、學校），平臺回 200 加空白內容，不是 []
        if not text.strip():
            return "not_found", []

        for keyword in PLATFORM_ERROR_KEYWORDS:
            if keyword in text:
                self._log(tax_id, "ERROR", f"平臺錯誤：{keyword}")
                return "platform_error", []

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            self._log(tax_id, "ERROR", "回應不是 JSON（可能是網頁或錯誤頁）")
            return "platform_error", []

        if not data:
            return "not_found", []
        return "ok", data

    def _fetch_one(self, tax_id) -> RawRecord:
        status_code, text = self._request_with_retry(tax_id)
        status, items = self._parse(status_code, text, tax_id)

        if status == "not_found" and BUSINESS_API is None:
            self._log(tax_id, "INFO", "查無公司資料，且尚未設定商業登記 API")

        return RawRecord(
            source=self.source,
            record_key=tax_id,
            payload={"items": items},   # 完整保留 API 回應（SD staging 規定）
            run_id=self.run_id,
            status=status,
        )


if __name__ == "__main__":
    from etl.transformers.cleaning import summarize, transform

    extractor = GcisCompanyExtractor()
    records = list(extractor.extract(["20828393"]))
    result = transform(records)
    print("有效筆數:", len(result.valid))
    print("摘要:", summarize(records, result, extractor.run_id))




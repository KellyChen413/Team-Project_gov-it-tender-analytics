"""Dashboard 統一資料存取層（依 docs/api_contract.md 實作）。

設計原則（SD 第 11 節）：
- Dashboard 一律透過本模組取得資料，不直接連線資料庫。
- 支援兩種資料模式：
  1. ``mock``（預設）：讀取 ``docs/api/mock/*.json`` 並在記憶體內模擬篩選條件，
     讓前端與 7 張圖表在 API 尚未上線前即可完整開發與連動測試。
  2. ``api``：依 ``API_BASE_URL`` 呼叫 FastAPI 服務，待後端完成後一鍵切換即可。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MOCK_DIR = REPO_ROOT / "docs" / "api" / "mock"
DEFAULT_API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")

# 標的分類固定選項（對齊 db/schema.sql core.category）
CATEGORY_OPTIONS: dict[str, str] = {
    "84": "電腦及相關服務",
    "841": "與電腦硬體安裝有關之顧問服務",
    "842": "軟體執行服務",
    "843": "資料處理服務",
    "844": "資料庫服務",
    "845": "辦公室機器及設備(包括電腦)之維修服務",
    "849": "其他電腦服務",
}


class APIError(RuntimeError):
    """呼叫後端 API 或載入 Mock 失敗時拋出的統一例外。"""


@dataclass(frozen=True)
class FilterParams:
    """左側共用篩選列傳遞給所有圖表的標準參數（對齊 docs/api_contract.md）。"""

    year_from: int = 2024
    year_to: int = 2026
    agency: str | None = None      # 機關代碼（例：3.79.1）
    category: str | None = None    # 標的分類代碼（例：842）
    keyword: str | None = None     # 標案名稱關鍵字
    status: str | None = None      # open / awarded / failed

    def to_query_params(self, *, include_search_only: bool = False) -> dict[str, Any]:
        params: dict[str, Any] = {
            "year_from": self.year_from,
            "year_to": self.year_to,
        }
        if self.agency:
            params["agency"] = self.agency
        if self.category:
            params["category"] = self.category
        if include_search_only:
            if self.keyword:
                params["keyword"] = self.keyword
            if self.status:
                params["status"] = self.status
        return params


class TenderAPIClient:
    """政府資訊標案 API 客戶端（支援 Mock / 真實 API 雙模式）。"""

    def __init__(
        self,
        mode: str = "mock",
        base_url: str | None = None,
        mock_dir: Path | None = None,
        timeout: float = 10.0,
    ) -> None:
        if mode not in ("mock", "api"):
            raise ValueError(f"不支援的 mode: {mode}（僅接受 'mock' 或 'api'）")
        self.mode = mode
        self.base_url = (base_url or DEFAULT_API_BASE_URL).rstrip("/")
        self.mock_dir = Path(mock_dir) if mock_dir else DEFAULT_MOCK_DIR
        self.timeout = timeout
        self._session = requests.Session()

    # ------------------------------------------------------------------
    # 內部工具
    # ------------------------------------------------------------------
    def _load_mock(self, filename: str) -> Any:
        path = self.mock_dir / filename
        if not path.exists():
            raise APIError(f"找不到 Mock 檔案：{path}")
        with path.open("r", encoding="utf-8") as fp:
            return json.load(fp)

    def _get_json(self, endpoint: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{endpoint}"
        try:
            resp = self._session.get(url, params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise APIError(f"無法連線至 API（{url}）：{exc}") from exc
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("detail", resp.text)
            except ValueError:
                detail = resp.text
            raise APIError(f"API 回傳 {resp.status_code}：{detail}")
        return resp.json()

    @staticmethod
    def _year_of(date_str: str | None) -> int | None:
        if not date_str or len(date_str) < 4:
            return None
        try:
            return int(date_str[:4])
        except ValueError:
            return None

    # ------------------------------------------------------------------
    # 輔助選項清單（供共用篩選列使用）
    # ------------------------------------------------------------------
    def get_agency_options(self) -> list[tuple[str, str]]:
        """回傳 ``[(agency_code, agency_name), ...]`` 供側邊欄機關篩選下拉選單使用。"""
        agencies: dict[str, str] = {}
        try:
            trend_ag = self.get_trend(FilterParams(), group_by="agency", top=50)
            for row in trend_ag:
                code = row.get("group_code")
                name = row.get("group")
                if code and name:
                    agencies[str(code)] = str(name)
        except APIError:
            pass
        try:
            search_res = self.search_tenders(FilterParams(), page=1, page_size=100)
            for item in search_res.get("items", []):
                code = item.get("agency_code")
                name = item.get("agency_name")
                if code and name:
                    agencies.setdefault(str(code), str(name))
        except APIError:
            pass
        return sorted(agencies.items(), key=lambda x: x[1])

    # ------------------------------------------------------------------
    # GET /health
    # ------------------------------------------------------------------
    def get_health(self) -> dict[str, Any]:
        if self.mode == "mock":
            return {"status": "ok", "database": "mock"}
        return self._get_json("/health")

    # ------------------------------------------------------------------
    # GET /tender/search（Mars 負責後端；圖表 #7）
    # ------------------------------------------------------------------
    def search_tenders(
        self,
        filters: FilterParams,
        *,
        sort: str = "announce_date",
        order: str = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        if filters.year_from > filters.year_to:
            raise APIError("year_from 不可大於 year_to")

        if self.mode == "api":
            params = filters.to_query_params(include_search_only=True)
            params.update({"sort": sort, "order": order, "page": page, "page_size": page_size})
            return self._get_json("/tender/search", params=params)

        raw = self._load_mock("search.json")
        items: list[dict[str, Any]] = list(raw.get("items", []))
        filtered: list[dict[str, Any]] = []
        kw = (filters.keyword or "").strip().lower()

        for it in items:
            yr = self._year_of(it.get("announce_date") or it.get("award_date"))
            if yr is not None and not (filters.year_from <= yr <= filters.year_to):
                continue
            if filters.agency and it.get("agency_code") != filters.agency:
                continue
            if filters.category and it.get("category") != filters.category:
                continue
            if filters.status and it.get("status") != filters.status:
                continue
            if kw:
                haystack = " ".join(
                    [
                        str(it.get("title") or ""),
                        str(it.get("agency_name") or ""),
                        str(it.get("case_no") or ""),
                        " ".join(str(v.get("name") or "") for v in it.get("vendors") or []),
                    ]
                ).lower()
                if kw not in haystack:
                    continue
            filtered.append(it)

        reverse = order.lower() == "desc"
        filtered.sort(
            key=lambda x: (x.get(sort) is None, x.get(sort) or ("" if sort == "announce_date" else 0)),
            reverse=reverse,
        )
        total = len(filtered)
        start = max(page - 1, 0) * page_size
        paged = filtered[start : start + page_size]
        return {"items": paged, "total": total, "page": page, "page_size": page_size}

    # ------------------------------------------------------------------
    # GET /tender/trend（Tim 負責後端；圖表 #1、#2、#3、#6）
    # ------------------------------------------------------------------
    def get_trend(
        self,
        filters: FilterParams,
        *,
        granularity: str = "month",
        group_by: str = "none",
        top: int = 10,
    ) -> list[dict[str, Any]]:
        if filters.year_from > filters.year_to:
            raise APIError("year_from 不可大於 year_to")

        if self.mode == "api":
            params = filters.to_query_params(include_search_only=False)
            params.update({"granularity": granularity, "group_by": group_by, "top": top})
            return self._get_json("/tender/trend", params=params)

        # Mock 模式：依 group_by / granularity 載入並套用篩選
        if group_by == "agency":
            rows = list(self._load_mock("trend_agency.json"))
            if filters.agency:
                rows = [r for r in rows if r.get("group_code") == filters.agency]
            rows.sort(key=lambda r: r.get("award_total") or 0, reverse=True)
            return rows[:top]

        if group_by == "category":
            # docs/api/mock 尚未獨立提供 trend_category.json，由 search.json 依契約格式即時彙整
            # 與真實 /tender/trend 一致：關鍵字、狀態只套用於標案搜尋
            search_res = self.search_tenders(replace(filters, keyword=None, status=None), page=1, page_size=100)
            grouped: dict[str, dict[str, Any]] = {}
            for it in search_res["items"]:
                code = str(it.get("category") or "未分類")
                name = str(it.get("category_name") or CATEGORY_OPTIONS.get(code, code))
                rec = grouped.setdefault(
                    code,
                    {
                        "group": name,
                        "group_code": code,
                        "tender_count": 0,
                        "budget_total": 0,
                        "award_count": 0,
                        "award_total": 0,
                        "_rates": [],
                    },
                )
                rec["tender_count"] += 1
                rec["budget_total"] += it.get("budget_amount") or 0
                if it.get("award_amount") is not None:
                    rec["award_count"] += 1
                    rec["award_total"] += it["award_amount"]
                if it.get("award_rate") is not None:
                    rec["_rates"].append(float(it["award_rate"]))
            out: list[dict[str, Any]] = []
            for rec in grouped.values():
                rates = rec.pop("_rates")
                rec["avg_award_rate"] = round(sum(rates) / len(rates), 3) if rates else None
                out.append(rec)
            out.sort(key=lambda r: r.get("award_total") or 0, reverse=True)
            return out[:top]

        # 時間序列（group_by == "none"）
        months = list(self._load_mock("trend_month.json"))
        months = [
            r
            for r in months
            if (yr := self._year_of(r.get("period"))) is None or (filters.year_from <= yr <= filters.year_to)
        ]
        if granularity == "month":
            return months

        # 依契約格式動態彙整為 quarter 或 year
        buckets: dict[str, dict[str, Any]] = {}
        for row in months:
            period = str(row.get("period") or "")
            if len(period) < 7:
                continue
            yr_s, mo_s = period[:4], period[5:7]
            key = f"{yr_s}-Q{(int(mo_s) - 1) // 3 + 1}" if granularity == "quarter" else yr_s
            rec = buckets.setdefault(
                key,
                {
                    "period": key,
                    "tender_count": 0,
                    "budget_total": 0,
                    "award_count": 0,
                    "award_total": 0,
                    "_rates": [],
                },
            )
            rec["tender_count"] += int(row.get("tender_count") or 0)
            rec["budget_total"] += int(row.get("budget_total") or 0)
            rec["award_count"] += int(row.get("award_count") or 0)
            rec["award_total"] += int(row.get("award_total") or 0)
            if row.get("avg_award_rate") is not None:
                rec["_rates"].append(float(row["avg_award_rate"]))
        result: list[dict[str, Any]] = []
        for key in sorted(buckets):
            rec = buckets[key]
            rates = rec.pop("_rates")
            rec["avg_award_rate"] = round(sum(rates) / len(rates), 3) if rates else None
            result.append(rec)
        return result

    def get_tender_count(self, filters: FilterParams) -> int:
        """區間內不重複的標案件數（KPI 用）。

        每個標案只屬於一個分類，依分類加總不會重複；依月份加總會重複計算跨月分批決標的標案。
        """
        # Mock 的分類資料只由少數搜尋範例彙整，改用月份加總才與其他 KPI 一致
        group_by = "none" if self.mode == "mock" else "category"
        rows = self.get_trend(filters, group_by=group_by, top=100)
        return sum(int(r.get("tender_count") or 0) for r in rows)

    # ------------------------------------------------------------------
    # GET /tender/vendor（Kelly 負責後端；圖表 #4、#5 與單一廠商明細）
    # ------------------------------------------------------------------
    def get_vendors_top(self, filters: FilterParams, *, top: int = 10) -> list[dict[str, Any]]:
        if filters.year_from > filters.year_to:
            raise APIError("year_from 不可大於 year_to")

        if self.mode == "api":
            params = filters.to_query_params(include_search_only=False)
            params["top"] = top
            return self._get_json("/tender/vendor", params=params)

        rows = [r for r in self._load_mock("vendor_top.json") if r.get("tax_id") != "00000000"]
        if filters.agency:
            # Mock 依 agency_name 對照篩選
            ag_map = dict(self.get_agency_options())
            target_name = ag_map.get(filters.agency)
            if target_name:
                rows = [
                    r
                    for r in rows
                    if any(a.get("agency_name") == target_name for a in r.get("top_agencies") or [])
                ]
        rows.sort(key=lambda r: r.get("award_total") or 0, reverse=True)
        return rows[:top]

    def compare_vendors(self, filters: FilterParams, tax_ids: list[str]) -> list[dict[str, Any]]:
        clean_ids = [t.strip() for t in tax_ids if t and t.strip()]
        if not clean_ids:
            return []
        if len(clean_ids) > 5:
            raise APIError("最多同時比較 5 家廠商（tax_ids 上限為 5）")

        if self.mode == "api":
            params = filters.to_query_params(include_search_only=False)
            params["tax_ids"] = ",".join(clean_ids)
            return self._get_json("/tender/vendor", params=params)

        all_rows = {str(r["tax_id"]): r for r in self._load_mock("vendor_top.json")}
        return [all_rows[tid] for tid in clean_ids if tid in all_rows]

    def get_vendor_detail(self, filters: FilterParams, tax_id: str) -> dict[str, Any]:
        clean_id = (tax_id or "").strip()
        if not clean_id:
            raise APIError("請提供統編 tax_id")

        if self.mode == "api":
            params = filters.to_query_params(include_search_only=False)
            params["tax_id"] = clean_id
            return self._get_json("/tender/vendor", params=params)

        detail = self._load_mock("vendor_detail.json")
        if str(detail.get("tax_id")) == clean_id:
            return detail
        # 若查詢其他 Mock 廠商，從 vendor_top + search.json 組合出符合契約的明細
        for row in self._load_mock("vendor_top.json"):
            if str(row.get("tax_id")) == clean_id:
                search_items = self._load_mock("search.json").get("items", [])
                awards = [
                    {
                        "tender_id": it["tender_id"],
                        "case_no": it["case_no"],
                        "title": it["title"],
                        "agency_name": it["agency_name"],
                        "award_date": it["award_date"],
                        "award_amount": it["award_amount"],
                    }
                    for it in search_items
                    if any(str(v.get("tax_id")) == clean_id for v in it.get("vendors") or [])
                ]
                merged = dict(row)
                merged["awards"] = awards
                return merged
        raise APIError(f"找不到統編 {clean_id} 的廠商資料（404）")

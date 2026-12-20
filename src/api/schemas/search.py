"""GET /tender/search 回應 Schema（對齊 docs/api_contract.md 第 2 節）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SearchVendorItem(BaseModel):
    """標案的一家得標廠商。"""

    # 佔位廠商（統編查不到）依契約第 1 節回傳 tax_id="00000000"、name="UNKNOWN"
    tax_id: str = Field(..., description="統一編號（8 碼數字字串）；統編不明時為佔位 00000000")
    name: str = Field(..., description="廠商名稱（商工名稱優先；統編不明時為佔位 UNKNOWN）")


class SearchItem(BaseModel):
    """搜尋結果中的一筆標案。"""

    tender_id: str = Field(..., description="標案識別碼（機關代碼|案號）")
    agency_code: str = Field(..., description="機關代碼")
    agency_name: str = Field(..., description="機關名稱")
    case_no: str = Field(..., description="標案案號")
    title: str = Field(..., description="標案名稱")
    category: str = Field(..., description="標的分類代碼，例如 843")
    category_name: str | None = Field(default=None, description="標的分類名稱")
    budget_amount: int | float | None = Field(default=None, description="預算金額（新台幣元）；分批決標為各批加總")
    announce_date: str | None = Field(default=None, description="決標公告日期（YYYY-MM-DD）；分批決標取最早一批")
    status: Literal["open", "awarded", "failed"] = Field(..., description="open／awarded／failed；目前資料只有 awarded")
    award_date: str | None = Field(default=None, description="決標日期（YYYY-MM-DD）；分批決標取最晚一批")
    award_amount: int | float | None = Field(default=None, description="決標金額（新台幣元）；分批決標為各批加總")
    award_rate: float | None = Field(default=None, description="決標率（award_amount / budget_amount，小數 3 位）")
    vendors: list[SearchVendorItem] = Field(default_factory=list, description="得標廠商；共同投標時有多家")


class SearchResponse(BaseModel):
    """GET /tender/search 回應格式。"""

    items: list[SearchItem] = Field(default_factory=list)
    total: int = Field(..., description="符合條件的標案總數（不受分頁影響）")
    page: int = Field(..., description="目前頁數（從 1 開始）")
    page_size: int = Field(..., description="每頁筆數")

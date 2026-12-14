"""/tender/vendor 與 /health 回應 Schema（對齊 docs/api_contract.md 第 4、5 節）。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """GET /health 回應格式。"""

    status: str = Field(..., examples=["ok"])
    database: str = Field(..., examples=["primary"])


class TopAgencyItem(BaseModel):
    """單一廠商常往來機關摘要（最多 3 筆，依 award_total 排序）。"""

    model_config = ConfigDict(from_attributes=True)

    agency_name: str = Field(..., description="機關名稱")
    award_count: int = Field(..., description="該機關單獨得標件數")
    award_total: int | float = Field(..., description="該機關單獨得標總金額（新台幣元）")


class VendorAwardItem(BaseModel):
    """明細模式下的單筆得標案件紀錄。"""

    model_config = ConfigDict(from_attributes=True)

    tender_id: str = Field(..., description="標案識別碼（機關代碼|案號）")
    case_no: str = Field(..., description="標案案號")
    title: str = Field(..., description="標案名稱")
    agency_name: str = Field(..., description="機關名稱")
    award_date: str | None = Field(default=None, description="決標日期（YYYY-MM-DD）")
    award_amount: int | float | None = Field(
        default=None,
        description="決標金額（新台幣元）；共同得標時為整案總額，不分攤",
    )
    n_winners: int = Field(..., description="該案得標廠商家數（1 為單獨得標）")
    is_joint: bool = Field(..., description="是否為共同得標（n_winners > 1）；摘要統計不計入共同得標")


class VendorSummary(BaseModel):
    """排行模式與比較模式的單一廠商摘要物件。"""

    model_config = ConfigDict(from_attributes=True)

    tax_id: str = Field(..., description="統一編號（8 碼數字字串，保留前導 0）")
    name: str = Field(..., description="採用廠商名稱（商工名稱優先）")
    company_status: str | None = Field(
        default=None,
        description="商工公司狀態（非公司型態查無時為 null）",
    )
    capital_amount: int | float | None = Field(
        default=None,
        description="資本額（新台幣元；非公司型態查無時為 null）",
    )
    award_count: int = Field(..., description="單獨得標件數")
    award_total: int | float = Field(..., description="單獨得標總金額（新台幣元）")
    avg_award_rate: float | None = Field(
        default=None,
        description="平均決標率（award_amount / budget_amount，取小數 3 位；無有效預算時為 null）",
    )
    top_agencies: list[TopAgencyItem] = Field(
        default_factory=list,
        description="前 3 大往來機關（依得標總額降冪）",
    )


class VendorDetail(VendorSummary):
    """明細模式回應物件（於 VendorSummary 基礎上附加 awards 得標明細）。"""

    awards: list[VendorAwardItem] = Field(
        default_factory=list,
        description="符合篩選條件的得標案件明細列表",
    )

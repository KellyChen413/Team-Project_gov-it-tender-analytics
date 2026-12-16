"""GET /tender/trend 之 Pydantic 回應與參數型別（對齊 docs/api_contract.md 第 3 節）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TrendGranularity = Literal["month", "quarter", "year"]
TrendGroupBy = Literal["none", "agency", "category"]


class TrendPeriodItem(BaseModel):
    """時間序列模式（group_by=none）單筆聚合結果。"""

    period: str = Field(..., description="時間區間：month=YYYY-MM、quarter=YYYY-Q1、year=YYYY", examples=["2024-03"])
    tender_count: int = Field(..., ge=0, description="不重複標案數", examples=[412])
    budget_total: float | None = Field(default=None, description="預算總額（新台幣元）", examples=[1250000000])
    award_count: int = Field(..., ge=0, description="決標公告數", examples=[398])
    award_total: float | None = Field(default=None, description="決標總額（新台幣元）", examples=[1103000000])
    avg_award_rate: float | None = Field(
        default=None,
        description="平均決標率（award_amount / budget_amount，小數 3 位；無有效預算時為 null）",
        examples=[0.912],
    )


class TrendGroupItem(BaseModel):
    """分組排行模式（group_by=agency 或 category）單筆聚合結果。"""

    group: str = Field(..., description="分組名稱（機關名稱或標的分類名稱）", examples=["範例部數位發展司"])
    group_code: str = Field(..., description="分組代碼（機關代碼或標的分類代碼）", examples=["A.15.2"])
    tender_count: int = Field(..., ge=0, description="不重複標案數", examples=[182])
    budget_total: float | None = Field(default=None, description="預算總額（新台幣元）", examples=[3650000000])
    award_count: int = Field(..., ge=0, description="決標公告數", examples=[176])
    award_total: float | None = Field(default=None, description="決標總額（新台幣元）", examples=[3320000000])
    avg_award_rate: float | None = Field(
        default=None,
        description="平均決標率（award_amount / budget_amount，小數 3 位；無有效預算時為 null）",
        examples=[0.928],
    )

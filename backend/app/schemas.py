"""Request models. Every client input is validated here before it reaches an engine:
types, ranges, lengths and allowed codes are enforced, and unknown fields are rejected."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Code = Annotated[str, Field(pattern=r"^[A-Z0-9-]{2,12}$")]
Category = Annotated[str, Field(pattern=r"^[A-Za-z ]{2,30}$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DemandTransform(_Strict):
    type: Literal["demand"]
    multiplier: float = Field(ge=0.1, le=5.0)
    facility_codes: list[Code] | None = Field(default=None, max_length=20)
    medicine_codes: list[Code] | None = Field(default=None, max_length=20)
    categories: list[Category] | None = Field(default=None, max_length=20)


class SupplierDelayTransform(_Strict):
    type: Literal["supplier_delay"]
    days: int = Field(ge=0, le=60)
    supplier_ids: list[Annotated[int, Field(ge=1, le=100)]] | None = Field(default=None, max_length=10)


class StockLossTransform(_Strict):
    type: Literal["stock_loss"]
    fraction: float = Field(ge=0.0, le=1.0)
    facility_codes: list[Code] | None = Field(default=None, max_length=20)


class ClosureTransform(_Strict):
    type: Literal["closure"]
    facility_code: Code


Transform = Annotated[
    DemandTransform | SupplierDelayTransform | StockLossTransform | ClosureTransform,
    Field(discriminator="type"),
]


class ScenarioRequest(_Strict):
    name: str = Field(default="Custom scenario", min_length=1, max_length=80)
    transforms: list[Transform] = Field(min_length=1, max_length=8)


class DecisionRequest(_Strict):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=280)
    facility: Code | None = Field(default=None, description="Facility code of the person deciding, if not district")


REC_ID_PATTERN = r"^[A-Z]-[A-Za-z0-9-]{3,60}$"

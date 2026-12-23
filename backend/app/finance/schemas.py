from datetime import date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool, model_validator

from app.schemas import Currency, Description, Input, Name

Frequency = Literal["MONTHLY", "QUARTERLY", "SEMIANNUAL", "ANNUAL"]
Pricing = Literal["PER_SEAT", "FLAT_RATE"]
State = Literal["SCHEDULED", "ACTIVE", "CANCELLATION_SCHEDULED", "CANCELLED", "EXPIRED"]
Price = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,8})(\.[0-9]{1,2})?$")]
Quantity = Annotated[int, Field(strict=True, ge=1, le=1000000)]
Day = Annotated[date, Field(ge=date(1900, 1, 1), le=date(9900, 12, 31))]


class Update(Input):
    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("No changes supplied")
        for field in self.model_fields_set - {
            "department_id",
            "description",
            "end_date",
        }:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class PlanCreate(Input):
    name: Name
    vendor_id: UUID
    description: Description | None = None
    pricing_model: Pricing
    currency: Currency
    default_unit_price: Price
    billing_frequency: Frequency
    active: StrictBool = True


class PlanPatch(Update):
    name: Name | None = None
    description: Description | None = None
    default_unit_price: Price | None = None
    active: StrictBool | None = None


class PlanOut(PlanCreate):
    id: UUID
    organization_id: UUID
    created_at: datetime
    updated_at: datetime


class ContractCreate(Input):
    name: Name
    vendor_id: UUID
    plan_id: UUID
    department_id: UUID | None = None
    quantity: Quantity = 1
    unit_price: Price | None = None
    start_date: Day
    end_date: Day | None = None
    auto_renew: StrictBool = True


class ContractPatch(Update):
    name: Name | None = None
    department_id: UUID | None = None
    unit_price: Price | None = None
    quantity: Quantity | None = None
    end_date: Day | None = None
    auto_renew: StrictBool | None = None


class Cancel(Input):
    effective_date: Day | None = None


class ContractOut(ContractCreate):
    minimum_seats: int | None
    reduction_policy: str
    id: UUID
    organization_id: UUID
    unit_price: Price
    pricing_model: Pricing
    billing_frequency: Frequency
    currency: Currency
    status: State
    period_amount: str
    annualized_cost: str
    monthly_equivalent: str
    next_renewal: date | None
    cancellation_requested_at: datetime | None
    cancellation_effective_date: date | None
    created_at: datetime
    updated_at: datetime


class Total(BaseModel):
    currency: str
    annualized_cost: str
    monthly_equivalent: str


class Group(Total):
    id: UUID | None
    name: str


class Renewal(BaseModel):
    vendor_id: UUID
    billing_frequency: Frequency
    subscription_id: UUID
    name: str
    renewal_date: date
    currency: str
    amount: str


class Projection(BaseModel):
    currency: str
    amount: str


class Summary(BaseModel):
    as_of: date
    until: date
    total_count: int
    active_count: int
    scheduled_cancellation_count: int
    purchased_seats: int
    upcoming_renewal_count: int
    totals_by_currency: list[Total]
    renewals_by_currency: list[Projection]
    by_vendor: list[Group]
    by_department: list[Group]

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)


def timezone_name(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Expected an IANA time zone") from exc
    return value


def validate_website(value: HttpUrl) -> HttpUrl:
    if value.username or value.password or len(str(value)) > 2048:
        raise ValueError("Expected a public HTTP(S) URL without credentials")
    return value


Name = Annotated[str, StringConstraints(min_length=1, max_length=120)]
Slug = Annotated[
    str, StringConstraints(max_length=64, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
]
Currency = Literal["AUD", "USD", "NZD", "EUR", "GBP", "CAD", "JPY", "SGD"]
Zone = Annotated[str, Field(max_length=64), AfterValidator(timezone_name)]
Category = Annotated[str, Field(min_length=1, max_length=80)]
Description = Annotated[str, Field(max_length=500)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="after")
    def valid_text(self) -> Self:
        if any(isinstance(v, str) and "\x00" in v for v in self.__dict__.values()):
            raise ValueError("NUL is not valid text")
        return self


class Patch(Input):
    @model_validator(mode="after")
    def changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Supply at least one field")
        for key in self.model_fields_set - {"description", "category", "website"}:
            if getattr(self, key) is None:
                raise ValueError(f"{key} cannot be null")
        return self


class OrganizationCreate(Input):
    name: Name
    slug: Slug
    default_currency: Currency = "AUD"
    timezone: Zone = "Australia/Sydney"


class OrganizationPatch(Patch):
    name: Name | None = None
    slug: Slug | None = None
    default_currency: Currency | None = None
    timezone: Zone | None = None


class DepartmentCreate(Input):
    name: Name
    description: Description | None = None


class DepartmentPatch(Patch):
    name: Name | None = None
    description: Description | None = None


class VendorCreate(Input):
    name: Name
    website: Annotated[HttpUrl, AfterValidator(validate_website)] | None = None
    category: Category | None = None


class VendorPatch(Patch):
    name: Name | None = None
    website: Annotated[HttpUrl, AfterValidator(validate_website)] | None = None
    category: Category | None = None


class RecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    created_at: datetime
    updated_at: datetime


class OrganizationOut(RecordOut):
    slug: str
    default_currency: Currency
    timezone: str


class DepartmentOut(RecordOut):
    organization_id: UUID
    description: str | None


class VendorOut(RecordOut):
    organization_id: UUID
    website: str | None
    category: str | None

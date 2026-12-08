"""Schema definition for customer_profile:v1."""

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StrictInt,
    field_validator,
)
from pydantic.networks import validate_email
from pydantic_core import PydanticCustomError


class CustomerProfileV1(BaseModel):
    """Customer profile extraction model v1."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    name: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Full customer name",
    )
    email: EmailStr = Field(
        ...,
        max_length=320,
        description="Valid customer email address",
    )
    age: StrictInt | None = Field(
        default=None,
        ge=0,
        le=130,
        description="Customer age in years if provided, null otherwise",
    )

    @field_validator("name")
    @classmethod
    def validate_name_not_empty(cls, v: str) -> str:
        trimmed = v.strip()
        if not trimmed:
            raise ValueError("Customer name must not be empty after trimming")
        return trimmed

    @field_validator("email", mode="before")
    @classmethod
    def reject_rewritten_email(cls, value: object) -> object:
        """Keep the submitted text. EmailStr would otherwise rewrite it before it is stored."""
        if not isinstance(value, str):
            return value
        try:
            normalized = validate_email(value)[1]
        except PydanticCustomError:
            return value
        if value != normalized:
            raise ValueError("Email must be a bare addr-spec and must not require normalization")
        return value

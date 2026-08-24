from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, BeforeValidator, ConfigDict, PlainSerializer, WithJsonSchema

_MONEY_PATTERN = r"^(0|[1-9]\d*)(\.\d{1,2})?$"
_QUANTITY_PATTERN = r"^(0|[1-9]\d*)(\.\d{1,3})?$"
_EMAIL_MAX_LENGTH = 320
_TWO_PLACES = Decimal("0.01")
_EMAIL_FALLBACK_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$"
)


def _validate_email_320(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("value must be a string")
    stripped = value.strip()
    if len(stripped) > _EMAIL_MAX_LENGTH:
        raise ValueError("email must be at most 320 characters")
    try:
        info = validate_email(stripped, check_deliverability=False)
        normalized = info.normalized
        if len(normalized) > _EMAIL_MAX_LENGTH:
            raise ValueError("email must be at most 320 characters")
        return normalized
    except EmailNotValidError as exc:
        msg = str(exc)
        if "too long" in msg and len(stripped) <= _EMAIL_MAX_LENGTH:
            if _EMAIL_FALLBACK_RE.fullmatch(stripped) is None:
                raise ValueError(msg) from exc
            local, domain = stripped.rsplit("@", 1)
            return f"{local}@{domain.lower()}"
        raise ValueError(msg) from exc


Email320 = Annotated[
    str,
    BeforeValidator(_validate_email_320),
    WithJsonSchema({"type": "string", "format": "email", "maxLength": _EMAIL_MAX_LENGTH}),
]


def _validate_decimal_string_2dp(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        if value.is_nan() or value.is_infinite():
            raise ValueError(
                "value must be a plain decimal string with at most 2 fractional digits"
            )
        if value < 0:
            raise ValueError("money must be non-negative")
        exp = value.as_tuple().exponent
        if isinstance(exp, int) and exp < -2:
            raise ValueError(
                "value must be a plain decimal string with at most 2 fractional digits, no leading zeros"
            )
        return value
    if not isinstance(value, str):
        raise ValueError("value must be a decimal string")
    if re.fullmatch(_MONEY_PATTERN, value) is None:
        raise ValueError(
            "value must be a plain decimal string with at most 2 fractional digits, no leading zeros"
        )
    return Decimal(value)


def _validate_decimal_string_3dp_positive(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        if value.is_nan() or value.is_infinite():
            raise ValueError(
                "value must be a plain decimal string with at most 3 fractional digits"
            )
        if value <= 0:
            raise ValueError("value must be greater than zero")
        exp = value.as_tuple().exponent
        if isinstance(exp, int) and exp < -3:
            raise ValueError(
                "value must be a plain decimal string with at most 3 fractional digits, no leading zeros"
            )
        return value
    if not isinstance(value, str):
        raise ValueError("value must be a decimal string")
    if re.fullmatch(_QUANTITY_PATTERN, value) is None:
        raise ValueError(
            "value must be a plain decimal string with at most 3 fractional digits, no leading zeros"
        )
    dec = Decimal(value)
    if dec <= 0:
        raise ValueError("value must be greater than zero")
    return dec


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _serialize_money(value: Decimal) -> str:
    return format(quantize_money(value), "f")


def _serialize_quantity(value: Decimal) -> str:
    return format(value, "f")


DecimalString2 = Annotated[
    Decimal,
    BeforeValidator(_validate_decimal_string_2dp),
    PlainSerializer(_serialize_money, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": _MONEY_PATTERN}),
]

DecimalString3 = Annotated[
    Decimal,
    BeforeValidator(_validate_decimal_string_3dp_positive),
    PlainSerializer(_serialize_quantity, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": _QUANTITY_PATTERN}),
]


class CanonicalModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    def canonical_json(self) -> str:
        return json.dumps(self.model_dump(mode="json"), separators=(",", ":"), ensure_ascii=False)

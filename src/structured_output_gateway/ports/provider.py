from __future__ import annotations

import enum
from dataclasses import dataclass


class ProviderErrorKind(enum.StrEnum):
    auth = "auth"
    bad_request = "bad_request"
    rate_limit = "rate_limit"
    timeout = "timeout"
    unavailable = "unavailable"
    refusal = "refusal"
    content_policy = "content_policy"
    unknown = "unknown"


@dataclass(frozen=True, slots=True)
class ProviderError:
    kind: ProviderErrorKind
    detail: str | None = None

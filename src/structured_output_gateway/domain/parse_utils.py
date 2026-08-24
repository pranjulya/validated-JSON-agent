from __future__ import annotations

import re
from dataclasses import dataclass

_SANITIZED_RE = re.compile(r"^[A-Za-z0-9 _.,:\'\"\-]{1,120}$")
_MAX_LEN = 120


@dataclass(frozen=True, slots=True)
class ParseLocation:
    value: str

    def __post_init__(self) -> None:
        if not self.value or len(self.value) > _MAX_LEN:
            msg = "parse location must be 1-120 characters"
            raise ValueError(msg)
        if any(ch in self.value for ch in ("\n", "\r", "\x00")):
            msg = "parse location must be single-line"
            raise ValueError(msg)
        if _SANITIZED_RE.fullmatch(self.value) is None:
            msg = "parse location contains disallowed characters"
            raise ValueError(msg)

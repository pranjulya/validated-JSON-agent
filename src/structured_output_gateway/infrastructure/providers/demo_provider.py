"""Offline rule-based provider so the gateway runs end to end without an LLM API key.

This is NOT a language model. It extracts fields with regular expressions so students can
exercise the full HTTP -> validation -> audit pipeline locally. Unparseable input yields an
empty object, which the gateway then rejects through its normal validation path.
"""

import json
import re
from typing import Any

from structured_output_gateway.domain.types import UsageMetrics
from structured_output_gateway.ports.provider import (
    LLMProviderPort,
    ProviderRequest,
    ProviderResponse,
)

_SOURCE_RE = re.compile(r"<source_text>\n?(.*?)\n?</source_text>", re.DOTALL)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_NAME_RE = re.compile(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+){1,2})\b")
_AGE_RE = re.compile(r"(?:\bage\s*:?\s*|\()(\d{1,3})\b|\b(\d{1,3})\s*(?:years|yrs|y/o)", re.I)
_MONEY = r"\$?([\d,]+\.\d{2})"
_ITEM_RE = re.compile(rf"(\d+)\s*x\s+(.+?)\s+at\s+{_MONEY}(?:\s+each)?\s*\(\s*{_MONEY}\s*\)", re.I)


def _source_text(request: ProviderRequest) -> str:
    for message in reversed(request.messages):
        match = _SOURCE_RE.search(message.content)
        if match:
            return match.group(1)
    return ""


def _money(value: str) -> str:
    return value.replace(",", "")


def _customer_profile(text: str) -> dict[str, Any]:
    email = _EMAIL_RE.search(text)
    name = _NAME_RE.search(text)
    age = _AGE_RE.search(text)
    if not email or not name:
        return {}
    age_value = next((g for g in age.groups() if g), None) if age else None
    return {
        "name": name.group(1),
        "email": email.group(0),
        "age": int(age_value) if age_value else None,
    }


def _invoice(text: str) -> dict[str, Any]:
    number = re.search(r"\b(INV[-\w]*\d[-\w]*)", text)
    date = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    currency = re.search(r"\bin\s+([A-Z]{3})\b", text)
    items = [
        {
            "description": m.group(2).strip(),
            "quantity": m.group(1),
            "unit_price": _money(m.group(3)),
            "line_total": _money(m.group(4)),
        }
        for m in _ITEM_RE.finditer(text)
    ]
    totals = {
        key: re.search(rf"\b{key}\s+{_MONEY}", text, re.I) for key in ("subtotal", "tax", "total")
    }
    if not (number and date and currency and items) or not all(totals.values()):
        return {}
    return {
        "invoice_number": number.group(1),
        "invoice_date": date.group(1),
        "currency": currency.group(1),
        "line_items": items,
        "subtotal": _money(totals["subtotal"].group(1)),  # type: ignore[union-attr]
        "tax": _money(totals["tax"].group(1)),  # type: ignore[union-attr]
        "total": _money(totals["total"].group(1)),  # type: ignore[union-attr]
    }


def _support_ticket(text: str) -> dict[str, Any]:
    lowered = text.lower()
    if any(w in lowered for w in ("breach", "hack", "phishing", "unauthorized", "vulnerab")):
        category = "security"
    elif any(w in lowered for w in ("invoice", "charge", "refund", "billed", "payment")):
        category = "billing"
    elif any(w in lowered for w in ("login", "log in", "account", "password", "sign in")):
        category = "account"
    elif any(w in lowered for w in ("error", "crash", "bug", "timeout", "outage", "down")):
        category = "technical"
    else:
        category = "other"

    if any(w in lowered for w in ("urgent", "immediately", "asap", "outage", "breach")):
        priority = "urgent"
    elif category == "security" or any(w in lowered for w in ("cannot", "can't", "unable")):
        priority = "high"
    elif any(w in lowered for w in ("question", "minor", "when you can")):
        priority = "low"
    else:
        priority = "medium"

    stripped = " ".join(text.split())
    if len(stripped) < 5:
        return {}
    title = re.split(r"(?<=[.!?])\s", stripped, maxsplit=1)[0][:80]
    description = stripped if len(stripped) >= 10 else f"{stripped} (no further details)"
    return {
        "title": title if len(title) >= 5 else description[:80],
        "category": category,
        "priority": priority,
        "description": description[:4000],
    }


_EXTRACTORS = {
    "customer_profile": _customer_profile,
    "invoice_extraction": _invoice,
    "support_ticket": _support_ticket,
}


class DemoProvider(LLMProviderPort):
    """Deterministic regex-based stand-in for an LLM provider."""

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        extractor = _EXTRACTORS.get(str(request.provider_safe_schema.get("name")))
        payload = extractor(_source_text(request)) if extractor else {}
        raw = json.dumps(payload)
        return ProviderResponse(
            success=True,
            raw_text=raw,
            finish_reason="stop",
            provider_request_id="demo_offline",
            usage=UsageMetrics(input_tokens=0, output_tokens=0, latency_ms=1.0),
        )

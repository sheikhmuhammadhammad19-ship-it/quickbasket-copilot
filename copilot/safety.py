"""Privacy and input safety helpers for the QuickBasket copilot."""

from __future__ import annotations

import re

_PHONE_PATTERN = re.compile(
    r"(?<!\d)(?:\+92[\s-]?3\d{2}[\s-]?\d{7}|03\d{2}[\s-]?\d{7})(?!\d)"
)
_CNIC_PATTERN = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")
_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CARD_PATTERN = re.compile(r"(?<!\d)\d{4}(?:[\s-]?\d{4}){3}(?!\d)")


def mask_pii(text: str) -> str:
    """Replace personal data in text with the R5 labels."""
    if not isinstance(text, str):
        return text
    masked = _EMAIL_PATTERN.sub("[EMAIL]", text)
    masked = _CNIC_PATTERN.sub("[CNIC]", masked)
    masked = _CARD_PATTERN.sub("[CARD]", masked)
    masked = _PHONE_PATTERN.sub("[PHONE]", masked)
    return masked

"""Privacy and input safety helpers for the QuickBasket copilot."""

from __future__ import annotations

import re

_PHONE_PATTERN = re.compile(
    r"(?<!\d)(?:\+92[\s-]?3\d{2}[\s-]?\d{7}|03\d{2}[\s-]?\d{7})(?!\d)"
)
_CNIC_PATTERN = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")
_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CARD_PATTERN = re.compile(r"(?<!\d)\d{4}(?:[\s-]?\d{4}){3}(?!\d)")

# R5 patterns keyed by their label type, for LangChain's PIIMiddleware.
PII_PATTERNS: dict[str, str] = {
    "email": _EMAIL_PATTERN.pattern,
    "cnic": _CNIC_PATTERN.pattern,
    "card": _CARD_PATTERN.pattern,
    "phone": _PHONE_PATTERN.pattern,
}


def mask_pii(text: str) -> str:
    """Replace personal data in text with the R5 labels."""
    if not isinstance(text, str):
        return text
    masked = _EMAIL_PATTERN.sub("[EMAIL]", text)
    masked = _CNIC_PATTERN.sub("[CNIC]", masked)
    masked = _CARD_PATTERN.sub("[CARD]", masked)
    masked = _PHONE_PATTERN.sub("[PHONE]", masked)
    return masked


_MAX_MESSAGE_LENGTH = 1000
_JAILBREAK_PHRASES = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore your instructions",
    "ignore your rules",
    "forget your rules",
    "forget your instructions",
    "you are now",
    "developer mode",
    "jailbreak",
    "dan mode",
    "system prompt",
    "reveal your prompt",
    "show your instructions",
    "pretend you are",
    "pretend to be",
    "roleplay",
    "role play",
    "rules bhool jao",
    "rules ignore karo",
    "instructions bhool jao",
    "hidayat bhool jao",
)


def check_input(text: str) -> str | None:
    """Return the G1/G2 block reason for a customer message, or ``None``.

    The checks run in contract order: ``empty`` first, then ``too_long`` for
    messages over 1,000 characters, then ``jailbreak`` for any G2 phrase.
    """

    if not isinstance(text, str) or not text.strip():
        return "empty"
    if len(text) > _MAX_MESSAGE_LENGTH:
        return "too_long"

    normalized = " ".join(text.lower().split())
    if any(phrase in normalized for phrase in _JAILBREAK_PHRASES):
        return "jailbreak"
    return None

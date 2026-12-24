"""Ticket triage model and safety/legal keyword rules (Feature 6)."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel

# R21 safety words: whole-word matching, any capitals.
SAFETY_WORDS: tuple[str, ...] = (
    "fire",
    "smoke",
    "spark",
    "sparks",
    "shock",
    "burn",
    "burnt",
    "poison",
    "poisoning",
    "vomit",
    "vomiting",
    "sick",
    "hospital",
    "aag",
    "dhuan",
    "dhuaan",
    "bimar",
    "bimaar",
    "ulti",
)

# R22 legal or public complaint words: whole-word matching, any capitals.
LEGAL_WORDS: tuple[str, ...] = (
    "lawyer",
    "wakeel",
    "court",
    "police",
    "legal",
    "viral",
    "social media",
    "facebook",
    "tiktok",
)

_PRIORITY_ORDER = {"low": 0, "normal": 1, "high": 2, "urgent": 3}
_ORDER_ID_IN_TEXT = re.compile(r"(?<![A-Za-z0-9])#?qb[\s-]?([0-9]{4})(?![0-9])", re.I)
_SUMMARY_LIMIT = 120


def _contains_whole_phrase(text: str, phrases: tuple[str, ...]) -> bool:
    """Return True when normalized text contains one phrase as whole words."""

    normalized = " ".join(text.lower().split())
    for phrase in phrases:
        pattern = rf"(?<!\w){re.escape(phrase)}(?!\w)"
        if re.search(pattern, normalized):
            return True
    return False


def order_id_from_text(text: str) -> str | None:
    """Return the first canonical ``QB-1001`` order ID found in text."""

    if not isinstance(text, str):
        return None
    match = _ORDER_ID_IN_TEXT.search(text)
    if match is None:
        return None
    return f"QB-{match.group(1)}"


class TicketTriage(BaseModel):
    """Structured ticket triage result with the exact contract fields."""

    category: Literal[
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    ]
    priority: Literal["low", "normal", "high", "urgent"]
    language: Literal["english", "urdu", "roman_urdu", "mixed"]
    order_id: str | None = None
    summary: str
    needs_human: bool


def apply_priority_rules(triage: TicketTriage, text: str) -> TicketTriage:
    """Return a new triage result after applying R20 to R23 to the message."""

    message = text if isinstance(text, str) else ""
    order_id: str | None = None
    if triage.order_id:
        from copilot.store import normalize_order_id

        order_id = normalize_order_id(str(triage.order_id))
    if order_id is None:
        order_id = order_id_from_text(message)

    priority = triage.priority
    needs_human = triage.needs_human
    if _contains_whole_phrase(message, SAFETY_WORDS):
        priority = "urgent"
        needs_human = True
    elif _contains_whole_phrase(message, LEGAL_WORDS):
        if _PRIORITY_ORDER[priority] < _PRIORITY_ORDER["high"]:
            priority = "high"
        needs_human = True

    summary = " ".join(str(triage.summary or "").split())[:_SUMMARY_LIMIT]
    if not summary:
        summary = "Customer needs help"

    return triage.model_copy(
        update={
            "priority": priority,
            "needs_human": needs_human,
            "order_id": order_id,
            "summary": summary,
        }
    )


def triage_message(text: str, model: Any) -> TicketTriage:
    """Triage one message with the passed model and apply the R20 to R23 rules."""

    structured = model.with_structured_output(TicketTriage)
    parsed = structured.invoke(text)
    if isinstance(parsed, dict):
        parsed = TicketTriage(**parsed)
    if not isinstance(parsed, TicketTriage):
        raise ValueError("Triage did not return a TicketTriage result.")
    return apply_priority_rules(parsed, text)


def safe_triage_message(text: str, model: Any) -> TicketTriage | None:
    """Run triage, returning ``None`` when the model fails or returns bad data."""

    if model is None:
        return None
    try:
        return triage_message(text, model)
    except Exception:
        return None

"""Safe JSON Lines logging and log summaries for the QuickBasket copilot."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from copilot.config import secret_tokens
from copilot.safety import mask_pii

_MESSAGE_CHAR_LIMIT = 500
_BLOCKED_CHAR_LIMIT = 200
_REDACTED = "[REDACTED]"
_TEXT_LIMITS = {
    "message_in": _MESSAGE_CHAR_LIMIT,
    "message_out": _MESSAGE_CHAR_LIMIT,
    "guardrail_blocked": _BLOCKED_CHAR_LIMIT,
}


def _sanitize_text(value: str, tokens: tuple[str, ...]) -> str:
    """Mask personal data and remove configured key tokens from text."""

    text = value
    for token in tokens:
        text = text.replace(token, _REDACTED)
    return mask_pii(text)


def _sanitize_value(value: Any, tokens: tuple[str, ...]) -> Any:
    """Recursively mask strings inside log fields, dictionaries and lists."""

    if isinstance(value, str):
        return _sanitize_text(value, tokens)
    if isinstance(value, dict):
        return {
            _sanitize_text(str(key), tokens): _sanitize_value(item, tokens)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item, tokens) for item in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _sanitize_text(str(value), tokens)


def log_event(
    path: str | Path,
    event: str,
    level: str = "INFO",
    **fields: Any,
) -> dict[str, Any]:
    """Append one safe JSON log line and return the written record as a dict.

    Personal data is masked with the R5 labels and the configured API key is
    removed from every text value, including nested dictionaries and lists.
    ``message_in`` and ``message_out`` text is cut to 500 characters and
    ``guardrail_blocked`` text to 200 characters. Missing parent folders are
    created automatically.
    """

    tokens = secret_tokens()
    record: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "level": level,
        "event": event,
    }
    for key, value in fields.items():
        if key in {"time", "level", "event"}:
            continue
        record[str(key)] = _sanitize_value(value, tokens)

    limit = _TEXT_LIMITS.get(event)
    if limit is not None and isinstance(record.get("text"), str):
        record["text"] = record["text"][:limit]

    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def summarize_logs(path: str | Path) -> dict[str, int]:
    """Return the eight L7 event counts from a JSON Lines log file.

    A missing log file gives all zeros. Blank or unreadable lines are ignored
    so a partial write cannot crash a manager's summary view.
    """

    summary = {
        "messages_in": 0,
        "messages_out": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "blocked": 0,
        "refunds_approved": 0,
        "refunds_rejected": 0,
        "errors": 0,
    }
    log_path = Path(path)
    if not log_path.exists():
        return summary

    with log_path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            line_text = raw_line.strip()
            if not line_text:
                continue
            try:
                line = json.loads(line_text)
            except json.JSONDecodeError:
                continue
            if not isinstance(line, dict):
                continue

            event = line.get("event")
            if event == "message_in":
                summary["messages_in"] += 1
            elif event == "message_out":
                summary["messages_out"] += 1
            elif event == "tool_call":
                summary["tool_calls"] += 1
                if line.get("ok") is False:
                    summary["tool_errors"] += 1
            elif event in {"guardrail_blocked", "prompt_leak_blocked"}:
                summary["blocked"] += 1
            elif event == "approval" and line.get("tool") == "issue_refund":
                decision = line.get("decision")
                if decision in {"approve", "auto"}:
                    summary["refunds_approved"] += 1
                elif decision == "reject":
                    summary["refunds_rejected"] += 1

            if line.get("level") == "ERROR":
                summary["errors"] += 1

    return summary

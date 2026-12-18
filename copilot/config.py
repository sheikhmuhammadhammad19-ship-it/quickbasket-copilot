"""Configuration and model setup for the QuickBasket copilot."""

from __future__ import annotations

import os
from datetime import date

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter


def _required_setting(name: str) -> str:
    """Return a required environment setting or raise a clear error."""
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(
            f"{name} is missing. Copy .env.example to .env and set {name}."
        )
    return value


def _requests_per_minute() -> int:
    """Read and validate the requests-per-minute limit."""
    raw_value = os.getenv("REQUESTS_PER_MINUTE", "6").strip() or "6"
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise RuntimeError("REQUESTS_PER_MINUTE must be a whole number.") from exc
    if value < 1:
        raise RuntimeError("REQUESTS_PER_MINUTE must be at least 1.")
    return value


def get_model() -> BaseChatModel:
    """Create the configured chat model with retries and rate limiting."""
    load_dotenv()
    _required_setting("GOOGLE_API_KEY")
    model_name = _required_setting("MODEL")
    if ":" not in model_name:
        raise RuntimeError(
            "MODEL must include its provider, for example "
            "'google_genai:gemini-3.1-flash-lite'."
        )

    requests_per_minute = _requests_per_minute()
    rate_limiter = InMemoryRateLimiter(
        requests_per_second=requests_per_minute / 60.0,
        check_every_n_seconds=0.1,
        max_bucket_size=1,
    )
    return init_chat_model(
        model_name,
        max_retries=3,
        rate_limiter=rate_limiter,
    )


def store_today() -> str:
    """Return the store's configured date as ISO text."""
    load_dotenv()
    value = _required_setting("STORE_TODAY")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise RuntimeError("STORE_TODAY must be a date like 2026-12-21.") from exc
    return value


def _main() -> None:
    """Make one real model call and print the reply."""
    try:
        reply = get_model().invoke("Reply with exactly: QuickBasket model check OK")
    except Exception as exc:
        raise SystemExit(f"Model check failed: {exc}") from exc
    print(reply.content)


if __name__ == "__main__":
    _main()

"""Configuration and model setup for the QuickBasket copilot."""

from __future__ import annotations

import os
import sys
from datetime import date

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from qdrant_client import QdrantClient

_SECRET_SETTING_NAMES = ("GOOGLE_API_KEY", "QDRANT_API_KEY")
_REDACTED = "[REDACTED]"


def secret_tokens() -> tuple[str, ...]:
    """Return configured key values and key setting names for scrubbing."""

    tokens = list(_SECRET_SETTING_NAMES)
    for name in _SECRET_SETTING_NAMES:
        value = os.getenv(name, "").strip()
        if value:
            tokens.append(value)
    unique = {token for token in tokens if token}
    return tuple(sorted(unique, key=len, reverse=True))


def scrub_secrets(text: str) -> str:
    """Replace configured key values and setting names with ``[REDACTED]``."""

    if not isinstance(text, str) or not text:
        return text
    for token in secret_tokens():
        text = text.replace(token, _REDACTED)
    return text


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
        timeout=10,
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


def _embedding_dim() -> int:
    """Read and validate the embedding size setting."""
    raw_value = os.getenv("EMBEDDING_DIM", "768").strip() or "768"
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise RuntimeError("EMBEDDING_DIM must be a whole number.") from exc
    if value < 1:
        raise RuntimeError("EMBEDDING_DIM must be at least 1.")
    return value


def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    """Create the configured embedding model without setting ``task_type``."""
    load_dotenv()
    model_name = _required_setting("EMBEDDING_MODEL")
    if model_name.startswith("fastembed:"):
        raise RuntimeError(
            "FastEmbed embeddings need the optional fastembed package. "
            "Ask the lead before installing it."
        )
    _required_setting("GOOGLE_API_KEY")
    return GoogleGenerativeAIEmbeddings(
        model=model_name,
        output_dimensionality=_embedding_dim(),
    )


def get_vector_client() -> QdrantClient:
    """Create a Qdrant client for the cloud when configured, else the local folder."""
    load_dotenv()
    url = os.getenv("QDRANT_URL", "").strip()
    if url:
        api_key = os.getenv("QDRANT_API_KEY", "").strip() or None
        return QdrantClient(url=url, api_key=api_key)

    path = os.getenv("QDRANT_PATH", "qdrant_data").strip() or "qdrant_data"
    return QdrantClient(path=path)


def _rag_check() -> None:
    """Check one real embedding and the configured Qdrant connection."""
    client = get_vector_client()
    try:
        vector = get_embeddings().embed_query("QuickBasket")
        print(f"Embedding length: {len(vector)}")
        client.get_collections()
        print("Qdrant OK")
    finally:
        client.close()


def _main() -> None:
    """Run the requested manual check."""
    if len(sys.argv) > 1:
        if sys.argv[1] == "rag":
            try:
                _rag_check()
            except Exception as exc:
                raise SystemExit(f"RAG check failed: {exc}") from exc
            return
        raise SystemExit(f"Unknown command: {sys.argv[1]}")

    try:
        reply = get_model().invoke("Reply with exactly: QuickBasket model check OK")
    except Exception as exc:
        raise SystemExit(f"Model check failed: {exc}") from exc
    print(reply.content)


if __name__ == "__main__":
    _main()

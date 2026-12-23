"""Setup tests for Phase 1 S1 to S7 and Phase 2 P3/P4."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from qdrant_client import QdrantClient

from copilot import config
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_S7_data_files_load() -> None:
    orders = json.loads((PROJECT_ROOT / "data" / "orders.json").read_text("utf-8"))
    products = json.loads((PROJECT_ROOT / "data" / "products.json").read_text("utf-8"))

    assert isinstance(orders, list)
    assert isinstance(products, list)
    assert len(orders) == 25
    assert len(products) == 20


def test_S7_fake_model_calls_one_tool_inside_agent() -> None:
    calls: list[str] = []

    @tool
    def echo(text: str) -> str:
        """Return the supplied text unchanged."""
        calls.append(text)
        return text

    model = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "echo",
                        "args": {"text": "hello"},
                        "id": "call-1",
                        "type": "tool_call",
                    }
                ],
            ),
            "Final reply",
        ]
    )
    agent = create_agent(model, tools=[echo])

    result = agent.invoke({"messages": [HumanMessage(content="Use the echo tool.")]})

    assert calls == ["hello"]
    assert result["messages"][-1].content == "Final reply"
    assert len(model.recorded_messages) == 2
    assert model.bound_tools


def test_S7_settings_are_read_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setenv("STORE_TODAY", "2026-12-21")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setenv("MODEL", "google_genai:gemini-3.1-flash-lite")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "6")

    assert config.store_today() == "2026-12-21"

    model = config.get_model()
    assert isinstance(model, BaseChatModel)
    assert model.max_retries == 3
    assert model.rate_limiter is not None
    assert model.temperature is None


def test_S4_get_model_requires_key_and_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("MODEL", "google_genai:gemini-3.1-flash-lite")

    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        config.get_model()

    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.delenv("MODEL", raising=False)

    with pytest.raises(RuntimeError, match="MODEL"):
        config.get_model()


def test_P3_get_embeddings_uses_embedding_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "768")

    embeddings = config.get_embeddings()

    assert isinstance(embeddings, GoogleGenerativeAIEmbeddings)
    assert embeddings.model == "gemini-embedding-001"
    assert embeddings.output_dimensionality == 768
    assert embeddings.task_type is None


def test_P3_get_vector_client_uses_local_path_when_url_empty(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)
    local_path = tmp_path / "qdrant_data"
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("QDRANT_API_KEY", "")
    monkeypatch.setenv("QDRANT_PATH", str(local_path))

    client = config.get_vector_client()
    try:
        assert isinstance(client, QdrantClient)
        assert local_path.exists()
        assert client.get_collections().collections == []
    finally:
        client.close()


def test_P4_fake_embeddings_are_deterministic() -> None:
    embeddings = fake_embeddings()

    first = embeddings.embed_query("refund policy")
    second = embeddings.embed_query("refund policy")
    other = embeddings.embed_query("delivery times")

    assert len(first) == 64
    assert first == second
    assert first != other


def test_P4_memory_qdrant_is_in_memory() -> None:
    client = memory_qdrant()
    try:
        assert isinstance(client, QdrantClient)
        assert client.get_collections().collections == []
    finally:
        client.close()

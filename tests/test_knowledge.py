"""Tests for Feature 4: help center knowledge base.

One test per acceptance criterion in ``specs/04-knowledge-base/spec.md``.
These tests never call Gemini or Qdrant Cloud and never use the network.
"""

from __future__ import annotations

from pathlib import Path

import pytest

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
HELP_DIR = DATA_DIR / "help"
REFUND_POLICY_TEXT = (
    "Approved refunds reach you in 3 to 5 working days. "
    "The delivery fee is not refunded."
)
DELIVERY_FEE_TEXT = (
    "The delivery fee is Rs 150 per order. Delivery is free when the items "
    "in your order cost Rs 5,000 or more."
)


class RecordingEmbeddings:
    """Record every document and query embedding call around real fakes."""

    def __init__(self, wrapped) -> None:
        self.wrapped = wrapped
        self.document_calls: list[list[str]] = []
        self.query_calls: list[str] = []

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.document_calls.append(list(texts))
        return self.wrapped.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        self.query_calls.append(text)
        return self.wrapped.embed_query(text)


class EqualVectorEmbeddings:
    """Give every text and query the same vector so all chunks match."""

    size = 64

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0] * self.size for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [1.0] * self.size


def _refund_policy_folder(tmp_path: Path) -> Path:
    """Create a temporary help folder containing only the Refund policy page."""
    folder = tmp_path / "refund_help"
    folder.mkdir()
    source = HELP_DIR / "07-refund-policy.md"
    (folder / source.name).write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return folder


def test_K1a_loads_all_20_help_pages() -> None:
    from copilot.knowledge import load_help_pages

    pages = load_help_pages(str(HELP_DIR))

    expected_files = sorted(path.name for path in HELP_DIR.glob("*.md"))
    assert len(expected_files) == 20
    assert len(pages) == 20
    assert [page.metadata["file"] for page in pages] == expected_files
    assert {page.metadata["title"] for page in pages} >= {
        "Payment methods",
        "Refund time limits",
        "Customer reviews",
    }


def test_K1b_delivery_page_title_sections_and_fee_text() -> None:
    from copilot.knowledge import load_help_pages

    pages = load_help_pages(str(HELP_DIR))
    delivery_page = next(
        page
        for page in pages
        if page.metadata["title"] == "Delivery times and fees"
    )

    sections = [
        line[3:].strip()
        for line in delivery_page.page_content.splitlines()
        if line.startswith("## ")
    ]
    assert sections == ["Delivery hours", "Delivery fee", "Same day and next day"]
    assert (
        "The delivery fee is Rs 150 per order. Delivery is free when the "
        "items in your order cost Rs 5,000 or more."
    ) in delivery_page.page_content


def test_K2a_splits_sections_and_keeps_source_metadata() -> None:
    from copilot.knowledge import load_help_pages, split_pages

    pages = load_help_pages(str(HELP_DIR))
    refund_page = next(
        page
        for page in pages
        if page.metadata["title"] == "Refund time limits"
    )

    chunks = split_pages([refund_page])

    assert [chunk.metadata["heading"] for chunk in chunks] == [
        "Fresh items",
        "Grocery and household items",
        "Electronics",
        "How we count days",
    ]
    for chunk in chunks:
        heading = chunk.metadata["heading"]
        assert chunk.metadata == {
            "file": "08-refund-time-limits.md",
            "title": "Refund time limits",
            "heading": heading,
            "source": f"Refund time limits › {heading}",
        }
    assert chunks[0].page_content == (
        "Fruit, vegetables, milk, bread, eggs and yogurt: within 1 day of "
        "delivery, for damaged, wrong item, missing or expired."
    )


def test_K2b_long_section_split_800_and_50_overlap() -> None:
    from langchain_core.documents import Document

    from copilot.knowledge import split_pages

    long_body = "0123456789" * 80 + "0"
    assert len(long_body) == 801
    page = Document(
        page_content="# Long page\n\n## Long section\n" + long_body,
        metadata={"file": "long.md", "title": "Long page"},
    )
    boundary_body = "abcdefghij" * 80
    assert len(boundary_body) == 800
    boundary_page = Document(
        page_content="# Boundary page\n\n## Exact section\n" + boundary_body,
        metadata={"file": "boundary.md", "title": "Boundary page"},
    )

    chunks = split_pages([page])
    boundary_chunks = split_pages([boundary_page])

    assert [len(chunk.page_content) for chunk in chunks] == [800, 51]
    assert all(len(chunk.page_content) <= 800 for chunk in chunks)
    assert chunks[0].page_content[-50:] == chunks[1].page_content[:50]
    assert len(chunks[0].page_content[-50:]) == 50
    assert chunks[0].page_content + chunks[1].page_content[50:] == long_body
    assert len(boundary_chunks) == 1
    assert boundary_chunks[0].page_content == boundary_body


def test_K3a_embeddings_used_for_index_and_query() -> None:
    from copilot.knowledge import (
        HelpSearch,
        build_index,
        load_help_pages,
        split_pages,
    )
    from tests.fakes import fake_embeddings, memory_qdrant

    embeddings = RecordingEmbeddings(fake_embeddings())
    client = memory_qdrant()
    try:
        summary = build_index(
            client,
            embeddings,
            collection="k3a_help",
            folder=HELP_DIR,
        )
        chunks = split_pages(load_help_pages(HELP_DIR))

        assert summary == {"pages": 20, "chunks": 53}
        embedded_texts = [
            text
            for call in embeddings.document_calls
            for text in call
        ]
        assert sorted(embedded_texts) == sorted(
            chunk.page_content for chunk in chunks
        )
        assert embeddings.query_calls == []

        query = "How much is the delivery fee?"
        result = HelpSearch(
            client,
            embeddings,
            collection="k3a_help",
        ).search(query)

        assert embeddings.query_calls == [query]
        assert set(result) == {"found", "results", "error"}
    finally:
        client.close()


def test_K4a_cloud_address_uses_configured_collection(
    monkeypatch,
    tmp_path: Path,
) -> None:
    from copilot import config
    from copilot.knowledge import build_index
    from tests.fakes import fake_embeddings, memory_qdrant

    client_calls: list[dict[str, object]] = []
    memory_client = memory_qdrant()

    def fake_qdrant_client(**kwargs: object):
        client_calls.append(kwargs)
        return memory_client

    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setattr(config, "QdrantClient", fake_qdrant_client)
    monkeypatch.setenv("QDRANT_URL", "https://example.cloud.qdrant.io:6333")
    monkeypatch.setenv("QDRANT_API_KEY", "test-qdrant-key")

    try:
        client = config.get_vector_client()
        assert client is memory_client
        assert client_calls == [
            {
                "url": "https://example.cloud.qdrant.io:6333",
                "api_key": "test-qdrant-key",
            }
        ]

        summary = build_index(
            client,
            fake_embeddings(),
            collection="quickbasket_help",
            folder=_refund_policy_folder(tmp_path),
        )

        assert summary == {"pages": 1, "chunks": 4}
        collection_names = {
            collection.name
            for collection in client.get_collections().collections
        }
        assert "quickbasket_help" in collection_names
        points, _ = client.scroll(
            collection_name="quickbasket_help",
            with_payload=True,
            with_vectors=True,
            limit=10,
        )
        assert len(points) == 4
        matching = [
            point
            for point in points
            if (point.payload or {}).get("page_content") == REFUND_POLICY_TEXT
        ]
        assert len(matching) == 1
        matching_point = matching[0]
        assert matching_point.payload["metadata"] == {
            "file": "07-refund-policy.md",
            "title": "Refund policy",
            "heading": "How refunds are paid",
            "source": "Refund policy › How refunds are paid",
        }
        expected_vector = fake_embeddings().embed_query(REFUND_POLICY_TEXT)
        norm = sum(value * value for value in expected_vector) ** 0.5
        assert list(matching_point.vector) == pytest.approx(
            [value / norm for value in expected_vector],
            abs=1e-6,
        )
    finally:
        memory_client.close()


def test_K4b_empty_cloud_address_uses_local_qdrant_folder(
    monkeypatch,
    tmp_path: Path,
) -> None:
    from qdrant_client import QdrantClient

    from copilot import config
    from copilot.knowledge import build_index
    from tests.fakes import fake_embeddings

    local_path = tmp_path / "local_qdrant"
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("QDRANT_API_KEY", "")
    monkeypatch.setenv("QDRANT_PATH", str(local_path))

    client = config.get_vector_client()
    try:
        assert isinstance(client, QdrantClient)
        assert local_path.exists()

        summary = build_index(
            client,
            fake_embeddings(),
            collection="quickbasket_help",
            folder=_refund_policy_folder(tmp_path),
        )

        assert summary == {"pages": 1, "chunks": 4}
        points, _ = client.scroll(
            collection_name="quickbasket_help",
            with_payload=True,
            limit=10,
        )
        assert len(points) == 4
        assert any(
            (point.payload or {}).get("page_content") == REFUND_POLICY_TEXT
            for point in points
        )
    finally:
        client.close()

    reopened = QdrantClient(path=str(local_path))
    try:
        collection_names = {
            collection.name
            for collection in reopened.get_collections().collections
        }
        assert "quickbasket_help" in collection_names
        points, _ = reopened.scroll(
            collection_name="quickbasket_help",
            with_payload=True,
            limit=10,
        )
        assert len(points) == 4
    finally:
        reopened.close()


def _count_points(client, collection: str) -> int:
    points, _ = client.scroll(
        collection_name=collection,
        with_payload=True,
        limit=1000,
    )
    return len(points)


def test_K5a_rebuild_replaces_collection_and_prints_counts(
    monkeypatch,
    capsys,
) -> None:
    from qdrant_client import models

    from copilot import cli, config
    from tests.fakes import fake_embeddings, memory_qdrant

    collection = "configured_help"
    close_calls: list[bool] = []
    client = memory_qdrant()
    client.close = lambda: close_calls.append(True)
    client.create_collection(
        collection_name=collection,
        vectors_config=models.VectorParams(
            size=64,
            distance=models.Distance.COSINE,
        ),
    )
    client.upsert(
        collection_name=collection,
        points=[
            models.PointStruct(
                id=1,
                vector=[0.0] * 64,
                payload={"stale": True},
            )
        ],
    )

    monkeypatch.setenv("QDRANT_COLLECTION", collection)
    monkeypatch.setattr(config, "get_embeddings", fake_embeddings)
    monkeypatch.setattr(config, "get_vector_client", lambda: client)

    exit_code = cli.main(["rebuild-index"])
    output = capsys.readouterr().out

    assert exit_code == 0
    assert "Pages: 20" in output
    assert "Chunks: 53" in output
    assert _count_points(client, collection) == 53
    points, _ = client.scroll(
        collection_name=collection,
        with_payload=True,
        limit=100,
    )
    assert all("stale" not in (point.payload or {}) for point in points)
    assert all("page_content" in (point.payload or {}) for point in points)
    assert close_calls == [True]


def test_K5b_rebuild_twice_same_counts_no_duplicates(
    monkeypatch,
    capsys,
) -> None:
    from copilot import cli, config
    from tests.fakes import fake_embeddings, memory_qdrant

    collection = "quickbasket_help"
    client = memory_qdrant()
    client.close = lambda: None
    monkeypatch.setenv("QDRANT_COLLECTION", collection)
    monkeypatch.setattr(config, "get_embeddings", fake_embeddings)
    monkeypatch.setattr(config, "get_vector_client", lambda: client)

    first_exit_code = cli.main(["rebuild-index"])
    first_output = capsys.readouterr().out
    second_exit_code = cli.main(["rebuild-index"])
    second_output = capsys.readouterr().out

    assert first_exit_code == 0
    assert second_exit_code == 0
    for output in (first_output, second_output):
        assert "Pages: 20" in output
        assert "Chunks: 53" in output

    points, _ = client.scroll(
        collection_name=collection,
        with_payload=True,
        limit=1000,
    )
    assert len(points) == 53
    assert len({point.id for point in points}) == 53


def test_K5_rebuild_twice_same_count_no_duplicates(tmp_path: Path) -> None:
    from qdrant_client import QdrantClient

    from copilot.knowledge import build_index
    from tests.fakes import fake_embeddings

    embeddings = fake_embeddings()
    local_path = tmp_path / "k5_rebuild_qdrant"
    collection = "k5_rebuild_help"

    for _ in range(3):
        client = QdrantClient(path=str(local_path))
        try:
            # Release local SQLite handles so Qdrant can delete the
            # collection's folder on Windows when the index is rebuilt.
            for loaded in client._client.collections.values():
                if loaded is not None:
                    loaded.close()

            summary = build_index(
                client,
                embeddings,
                collection=collection,
                folder=HELP_DIR,
            )

            assert summary == {"pages": 20, "chunks": 53}
            count_result = client.count(
                collection_name=collection,
                exact=True,
            )
            assert count_result.count == 53
            points, _ = client.scroll(
                collection_name=collection,
                with_payload=False,
                with_vectors=False,
                limit=1000,
            )
            assert len(points) == 53
            assert len({point.id for point in points}) == 53
        finally:
            client.close()


def test_K5_local_folder_rebuild_survives_reopen(tmp_path: Path) -> None:
    from qdrant_client import QdrantClient

    from copilot.knowledge import build_index
    from tests.fakes import fake_embeddings

    embeddings = fake_embeddings()
    local_path = tmp_path / "k5_reopen_qdrant"
    collection = "k5_reopen_help"

    for _ in range(3):
        client = QdrantClient(path=str(local_path))
        try:
            summary = build_index(
                client,
                embeddings,
                collection=collection,
                folder=HELP_DIR,
            )
            assert summary == {"pages": 20, "chunks": 53}
            count_result = client.count(
                collection_name=collection,
                exact=True,
            )
            assert count_result.count == 53
        finally:
            client.close()


def test_K6a_search_returns_best_chunk_with_source_and_score() -> None:
    from copilot.knowledge import HelpSearch, build_index
    from tests.fakes import fake_embeddings, memory_qdrant

    embeddings = fake_embeddings()
    client = memory_qdrant()
    try:
        build_index(client, embeddings, collection="k6a_help", folder=HELP_DIR)

        result = HelpSearch(
            client,
            embeddings,
            collection="k6a_help",
        ).search(REFUND_POLICY_TEXT)

        assert result["found"] is True
        assert result["error"] is None
        assert 1 <= len(result["results"]) <= 3
        top = result["results"][0]
        assert top["text"] == REFUND_POLICY_TEXT
        assert top["source"] == "Refund policy › How refunds are paid"
        assert top["file"] == "07-refund-policy.md"
        assert isinstance(top["score"], (int, float))
        scores = [item["score"] for item in result["results"]]
        assert scores == sorted(scores, reverse=True)
    finally:
        client.close()


def test_K6b_search_caps_at_three_best_first() -> None:
    from copilot.knowledge import HelpSearch, build_index
    from tests.fakes import memory_qdrant

    embeddings = EqualVectorEmbeddings()
    client = memory_qdrant()
    try:
        build_index(client, embeddings, collection="k6b_help", folder=HELP_DIR)

        result = HelpSearch(
            client,
            embeddings,
            collection="k6b_help",
        ).search("refund")

        assert result["found"] is True
        assert result["error"] is None
        assert len(result["results"]) == 3
        scores = [item["score"] for item in result["results"]]
        assert scores == sorted(scores, reverse=True)
    finally:
        client.close()


def test_K7a_below_min_score_returns_not_found() -> None:
    from copilot.knowledge import HelpSearch, build_index
    from tests.fakes import fake_embeddings, memory_qdrant

    embeddings = fake_embeddings()
    client = memory_qdrant()
    try:
        build_index(client, embeddings, collection="k7a_help", folder=HELP_DIR)

        result = HelpSearch(
            client,
            embeddings,
            collection="k7a_help",
            min_score=0.6,
        ).search("Do you sell wedding cakes?")

        assert result["found"] is False
        assert result["results"] == []
        assert result["error"] is None
    finally:
        client.close()


def test_K7b_score_at_or_above_min_score_is_found() -> None:
    from copilot.knowledge import HelpSearch, build_index
    from tests.fakes import fake_embeddings, memory_qdrant

    embeddings = fake_embeddings()
    client = memory_qdrant()
    try:
        build_index(client, embeddings, collection="k7b_help", folder=HELP_DIR)

        result = HelpSearch(
            client,
            embeddings,
            collection="k7b_help",
            min_score=0.6,
        ).search(DELIVERY_FEE_TEXT)

        assert result["found"] is True
        assert result["error"] is None
        top = result["results"][0]
        assert top["text"] == DELIVERY_FEE_TEXT
        assert top["source"] == "Delivery times and fees › Delivery fee"
        assert top["score"] >= 0.6
    finally:
        client.close()


def test_K8a_qdrant_failure_returns_clear_error_without_crash(
    monkeypatch,
) -> None:
    from copilot.knowledge import HelpSearch, build_index
    from tests.fakes import fake_embeddings, memory_qdrant

    embeddings = fake_embeddings()
    client = memory_qdrant()
    try:
        build_index(client, embeddings, collection="k8a_help", folder=HELP_DIR)

        def failing_query_points(*args, **kwargs):
            raise RuntimeError("Qdrant storage is unavailable")

        monkeypatch.setattr(client, "query_points", failing_query_points)

        result = HelpSearch(
            client,
            embeddings,
            collection="k8a_help",
            min_score=0.6,
        ).search("How are refunds paid?")

        assert result["found"] is False
        assert result["results"] == []
        assert isinstance(result["error"], str)
        assert result["error"].strip()
        assert "unavailable" in result["error"].lower()
    finally:
        client.close()

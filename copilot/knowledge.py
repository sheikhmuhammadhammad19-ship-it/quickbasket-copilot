"""Help center knowledge base loading, splitting, indexing and search."""

from __future__ import annotations

import uuid
from pathlib import Path

from langchain_core.documents import Document
from langchain_qdrant import QdrantVectorStore
from qdrant_client import models


def load_help_pages(folder: str | Path = "data/help") -> list[Document]:
    """Load every Markdown help page in sorted file order as a Document."""
    folder_path = Path(folder)
    pages: list[Document] = []
    for path in sorted(folder_path.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        title = next(
            (
                line[2:].strip()
                for line in content.splitlines()
                if line.startswith("# ")
            ),
            "",
        )
        pages.append(
            Document(
                page_content=content,
                metadata={"file": path.name, "title": title},
            )
        )
    return pages


def _split_body(body: str, max_chars: int) -> list[str]:
    """Split a section body into deterministic chunks with 50-character overlap."""
    overlap = 50
    if max_chars <= overlap:
        raise ValueError("max_chars must be greater than the 50-character overlap.")
    if len(body) <= max_chars:
        return [body]

    step = max_chars - overlap
    chunks: list[str] = []
    start = 0
    while start < len(body):
        chunks.append(body[start : start + max_chars])
        if start + max_chars >= len(body):
            break
        start += step
    return chunks


def split_pages(pages: list[Document], max_chars: int = 800) -> list[Document]:
    """Split pages at ``## `` headings and into bounded overlapping chunks."""
    chunks: list[Document] = []
    for page in pages:
        file_name = page.metadata.get("file", "")
        title = page.metadata.get("title", "")
        sections: list[tuple[str, list[str]]] = []
        current_heading: str | None = None
        current_lines: list[str] = []

        for line in page.page_content.splitlines():
            if line.startswith("## "):
                if current_heading is not None:
                    sections.append((current_heading, current_lines))
                current_heading = line[3:].strip()
                current_lines = []
            elif current_heading is not None:
                current_lines.append(line)

        if current_heading is not None:
            sections.append((current_heading, current_lines))

        for heading, lines in sections:
            body = "\n".join(lines).strip()
            for text in _split_body(body, max_chars):
                chunks.append(
                    Document(
                        page_content=text,
                        metadata={
                            "file": file_name,
                            "title": title,
                            "heading": heading,
                            "source": f"{title} › {heading}",
                        },
                    )
                )
    return chunks


def _embedding_dimension(embeddings: object) -> int:
    """Read the vector size from the passed-in embeddings without embedding."""
    candidates = (embeddings, getattr(embeddings, "wrapped", None))
    for attribute in (
        "output_dimensionality",
        "size",
        "dimensions",
        "dimension",
        "embedding_dim",
    ):
        for candidate in candidates:
            if candidate is None:
                continue
            value = getattr(candidate, attribute, None)
            if isinstance(value, int) and value > 0:
                return value
    raise ValueError("Could not determine the embedding size from embeddings.")


def build_index(
    client,
    embeddings,
    collection: str = "quickbasket_help",
    folder: str | Path = "data/help",
) -> dict[str, int]:
    """Delete and recreate the collection, then store every help chunk."""
    pages = load_help_pages(folder)
    chunks = split_pages(pages)

    if client.collection_exists(collection):
        client.delete_collection(collection)
    client.create_collection(
        collection_name=collection,
        vectors_config=models.VectorParams(
            size=_embedding_dimension(embeddings),
            distance=models.Distance.COSINE,
        ),
    )

    vector_store = QdrantVectorStore(
        client=client,
        collection_name=collection,
        embedding=embeddings,
        validate_embeddings=False,
        validate_collection_config=False,
    )
    if chunks:
        chunk_counts: dict[tuple[str, str], int] = {}
        ids: list[str] = []
        for chunk in chunks:
            file_name = str(chunk.metadata.get("file", ""))
            heading = str(chunk.metadata.get("heading", ""))
            key = (file_name, heading)
            chunk_index = chunk_counts.get(key, 0)
            chunk_counts[key] = chunk_index + 1
            ids.append(
                str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        f"{file_name}:{heading}:{chunk_index}",
                    )
                )
            )
        vector_store.add_documents(
            chunks,
            ids=ids,
            batch_size=len(chunks),
        )
    return {"pages": len(pages), "chunks": len(chunks)}


class HelpSearch:
    """Search the help index with the passed-in client and embeddings."""

    def __init__(
        self,
        client,
        embeddings,
        collection: str = "quickbasket_help",
        min_score: float = 0.7,
    ) -> None:
        self.client = client
        self.embeddings = embeddings
        self.collection = collection
        self.min_score = min_score

    def search(self, query: str) -> dict[str, object]:
        """Return at most the 3 best matches, safe against search failures."""
        try:
            query_vector = self.embeddings.embed_query(query)
            response = self.client.query_points(
                collection_name=self.collection,
                query=query_vector,
                limit=3,
                with_payload=True,
            )
            scored_points = sorted(
                response.points,
                key=lambda point: point.score,
                reverse=True,
            )[:3]
            results = []
            for point in scored_points:
                payload = point.payload or {}
                metadata = payload.get("metadata") or {}
                results.append(
                    {
                        "text": payload.get("page_content", ""),
                        "source": metadata.get("source", ""),
                        "file": metadata.get("file", ""),
                        "score": float(point.score),
                    }
                )
        except Exception as exc:
            return {
                "found": False,
                "results": [],
                "error": f"Help center search failed: {exc}",
            }

        if not results or results[0]["score"] < self.min_score:
            return {"found": False, "results": [], "error": None}
        return {"found": True, "results": results, "error": None}

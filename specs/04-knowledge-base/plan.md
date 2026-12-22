# Plan: Help center knowledge base

- Spec: specs/04-knowledge-base/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Setup already provides `get_embeddings()`, `get_vector_client()`, `fake_embeddings()` and `memory_qdrant()`, so Feature 4 adds `copilot/knowledge.py` and the `rebuild-index` CLI command without new packages. Load each supplied `.md` file as a LangChain `Document`; split at `## ` headings and slice long section bodies into at most 800-character windows with an exact 50-character overlap, keeping `file`, `title`, `heading` and `source`. Build or rebuild the collection by deleting it when present, creating it with the embedding dimension and storing all chunks; `HelpSearch.search` embeds the query with the same passed-in embeddings, asks Qdrant for the best matches, applies the cutoff and returns the exact result shape. Use only passed-in clients, embeddings and objects; no global data and no model creation in `knowledge.py`.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/knowledge.py` | New | `load_help_pages`, `split_pages`, `build_index`, `HelpSearch` and `HelpSearch.search`. |
| `copilot/cli.py` | Changed | Add `rebuild-index`, using config `get_embeddings()` and `get_vector_client()` plus `build_index`; keep existing commands unchanged. |
| `copilot/config.py` | Verify; no change expected | Existing `get_embeddings()` and `get_vector_client()` already implement the K3/K4 settings. |
| `tests/test_knowledge.py` | New | 14 criterion tests, one for each K1-a through K8-a, using only fakes. |
| `tests/fakes.py` | Verify; no change expected | Existing `fake_embeddings()` and `memory_qdrant()` are used by the tests. |
| `specs/04-knowledge-base/spec.md` | Changed at end | Status `Draft` becomes `Done`. |

## 3. Data

- Loaded page example: `page_content` is the raw Markdown of `08-refund-time-limits.md`; metadata is `{"file": "08-refund-time-limits.md", "title": "Refund time limits"}`.
- Chunk example: text is `"Fruit, vegetables, milk, bread, eggs and yogurt: within 1 day of delivery, for damaged, wrong item, missing or expired."`; metadata is `{"file": "08-refund-time-limits.md", "title": "Refund time limits", "heading": "Fresh items", "source": "Refund time limits › Fresh items"}`. The 20 supplied pages produce 20 page documents and 53 chunks.
- Qdrant point: one vector (64 numbers with fakes, `EMBEDDING_DIM` in production) plus the chunk text and its 4 metadata fields; one point per chunk in collection `quickbasket_help` by default.
- `build_index` return: `{"pages": 20, "chunks": 53}`.
- `HelpSearch.search` return example: `{"found": True, "results": [{"text": "Approved refunds reach you in 3 to 5 working days. The delivery fee is not refunded.", "source": "Refund policy › How refunds are paid", "file": "07-refund-policy.md", "score": 0.94}], "error": None}`. At most 3 results are returned; not-found and failure results have `found` false, empty `results`, and a clear `error` where applicable.

## 4. Functions

| Function | Input | Output | Rules |
|---|---|---|---|
| `load_help_pages(folder="data/help")` | Folder path | One page `Document` per `.md` file, with `file` and `title` metadata | K1 |
| `split_pages(pages, max_chars=800)` | Page documents | Chunk `Document`s split at `## ` headings, with `file`, `title`, `heading` and `source`; at most `max_chars` and 50-character overlap for long sections | K2 |
| `build_index(client, embeddings, collection="quickbasket_help", folder="data/help")` | Qdrant client, embeddings, collection name, folder | `{"pages": int, "chunks": int}` after deleting and recreating the collection and storing every chunk | K3, K4, K5 |
| `HelpSearch(client, embeddings, collection="quickbasket_help", min_score=0.6)` | Qdrant client, embeddings, collection name, cutoff | Search object holding those values | K3, K4, K6, K7, K8 |
| `HelpSearch.search(query)` | Query text | `{"found": bool, "results": [...], "error": str or None}` with at most 3 results, best first | K6, K7, K8 |
| `get_embeddings()` | None | Configured embedding model (existing) | K3 |
| `get_vector_client()` | None | Qdrant Cloud client when configured, otherwise local folder client (existing) | K4 |
| CLI command `rebuild-index` | None | Prints the page and chunk counts and exits 0 | K5 |

`build_index` gets the vector size from the passed-in embeddings, creates the collection with cosine distance, and stores chunks through the Qdrant vector store. `HelpSearch.search` uses the same client, embeddings and collection, requests the top 3 matches, sorts by score descending, applies `min_score`, and catches Qdrant/embedding errors to return a clear error without raising. The CLI reads `QDRANT_COLLECTION` with default `quickbasket_help` and closes the client in `finally`.

## 5. Screens

- No web screen in this feature. The CLI command `uv run python -m copilot.cli rebuild-index` prints the page count and chunk count, for example `Pages: 20` and `Chunks: 53`.
- Search output is a structured result for Feature 5's assistant; no UI is added yet.
- Existing `chat` and `logs` CLI commands and their output stay unchanged.

## 6. Test plan

All tests live in `tests/test_knowledge.py`. Every test uses `fake_embeddings()`, `memory_qdrant()`, `tmp_path`, or a test-local stub; no network, `.env`, Gemini, Qdrant Cloud or real model is used. K3-a uses a recording wrapper around `fake_embeddings()`; K6-b uses test-local equal-vector embeddings so more than 3 chunks pass the cutoff; K8-a makes the Qdrant search raise. K4-a monkeypatches the config Qdrant client class and uses `memory_qdrant()`; K4-b uses a local path under `tmp_path`.

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_K1a_loads_all_20_help_pages` | K1-a | `tests/test_knowledge.py` |
| `test_K1b_delivery_page_title_sections_and_fee_text` | K1-b | `tests/test_knowledge.py` |
| `test_K2a_splits_sections_and_keeps_source_metadata` | K2-a | `tests/test_knowledge.py` |
| `test_K2b_long_section_split_800_and_50_overlap` | K2-b | `tests/test_knowledge.py` |
| `test_K3a_embeddings_used_for_index_and_query` | K3-a | `tests/test_knowledge.py` |
| `test_K4a_cloud_address_uses_configured_collection` | K4-a | `tests/test_knowledge.py` |
| `test_K4b_empty_cloud_address_uses_local_qdrant_folder` | K4-b | `tests/test_knowledge.py` |
| `test_K5a_rebuild_replaces_collection_and_prints_counts` | K5-a | `tests/test_knowledge.py` |
| `test_K5b_rebuild_twice_same_counts_no_duplicates` | K5-b | `tests/test_knowledge.py` |
| `test_K6a_search_returns_best_chunk_with_source_and_score` | K6-a | `tests/test_knowledge.py` |
| `test_K6b_search_caps_at_three_best_first` | K6-b | `tests/test_knowledge.py` |
| `test_K7a_below_min_score_returns_not_found` | K7-a | `tests/test_knowledge.py` |
| `test_K7b_score_at_or_above_min_score_is_found` | K7-b | `tests/test_knowledge.py` |
| `test_K8a_qdrant_failure_returns_clear_error_without_crash` | K8-a | `tests/test_knowledge.py` |

## 7. Risks

- **Score scale:** use cosine distance consistently when creating the collection and searching; otherwise the K7 cutoff may reject good matches or accept weak ones. K6 and K7 tests catch this.
- **Chunk overlap:** generic text splitters can trim whitespace and produce less than 50 characters of overlap; use explicit character windows for long section bodies. K2-b catches length, overlap and text-loss errors.
- **Source label:** use the exact separator `›` with spaces, not `>` or `»`; K2-a and K6-a assert exact labels.
- **Chunk count:** the supplied 20 pages have 53 heading sections, all under 800 characters; any heading parsing mistake changes the counts. K1, K2 and K5 tests catch this.
- **Rebuild duplicates:** missing collection deletion or wrong vector size on rerun can leave duplicates; K5-a and K5-b pre-seed and rerun the command.
- **Failure containment:** exceptions from Qdrant or embeddings must be caught inside `HelpSearch.search`; K8-a checks for no crash and a clear error.
- **Test isolation:** use memory clients or `tmp_path`, close local clients, and share no global state; no real network or cloud calls in pytest.
- **CLI regressions:** `rebuild-index` must not change existing `chat` or `logs` behavior; the full pytest suite guards this.

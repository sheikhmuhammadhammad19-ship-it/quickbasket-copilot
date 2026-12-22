# Spec: Help center knowledge base

- Feature: 04 Help center knowledge base
- Status: Draft

> A spec says WHAT and WHY. No code, file names or libraries.

## 1. Goal

Customers need trustworthy answers from QuickBasket's help center instead of guesses. This feature loads the supplied help pages, splits them into traceable sections, indexes them for semantic search, and returns either the best matching sources with citations, "not found", or a clear error when the help center is unavailable.

## 2. User stories

- As a customer, I want help answers to come only from QuickBasket's help pages, so that I can trust the information I receive.
- As a support manager, I want every search result to name its page and section, so that answers are easy to verify.
- As an operator, I want the help index to rebuild cleanly from the supplied pages, so that updates are repeatable and never create duplicates.
- As a customer, I want a clear "not found" or unavailable response instead of a weak guess or a crash, so that I know when to ask for a person.

## 3. Rules

- **K1:** The supplied help center pages are the only source for help answers. Each page is a Markdown file with a page title and sections under headings; no outside content is used as a help answer source.
- **K2:** Pages are split into chunks at their section headings. A section longer than 800 characters is split again into chunks of at most 800 characters, with a 50-character overlap between consecutive chunks of that section. Every chunk remembers its source page, page title and section heading; its displayed source is `Page title › Section heading`, for example `Refund time limits › Fresh items`.
- **K3:** Every chunk is turned into an embedding using the embedding model selected in settings. Search queries use the same model as the stored chunks.
- **K4:** Chunks and their embeddings are stored in the Qdrant collection selected in settings. When a Qdrant Cloud address is configured, the cloud collection is used; when that address is empty, a local Qdrant folder is used.
- **K5:** The rebuild command deletes the configured collection if it exists, creates it again for the configured embedding size, and stores every chunk from every help page. It prints the number of pages and chunks. Running it twice in a row gives the same page and chunk counts and creates no duplicates.
- **K6:** Searching the help center returns at most the 3 best chunks, best first. Each result includes its text, its source in `Page title › Section heading` form, its page identity and its score.
- **K7:** If even the best-scoring chunk is below the minimum score configured in settings, the search reports "not found" with no results instead of returning weak matches.
- **K8:** If the help center cannot be reached or searched, the search reports a clear error, returns no results, and never crashes.

## 4. Acceptance criteria

### Help pages and chunks (K1 to K2)

- **K1-a:** Given the supplied help center contains 20 Markdown pages, when the pages are loaded, then there is one page for each supplied file, including "Payment methods", "Refund time limits" and "Customer reviews", and no other source is treated as a help page.
- **K1-b:** Given the page titled "Delivery times and fees", when it is loaded, then its sections include "Delivery hours", "Delivery fee" and "Same day and next day", and the "Delivery fee" text is "The delivery fee is Rs 150 per order. Delivery is free when the items in your order cost Rs 5,000 or more."
- **K2-a:** Given the page "Refund time limits" with sections "Fresh items", "Grocery and household items", "Electronics" and "How we count days", when the page is split, then each section becomes a chunk and every chunk keeps its source page, the page title "Refund time limits", its section heading and its source, for example `Refund time limits › Fresh items`.
- **K2-b:** Given a help section longer than 800 characters, when it is split, then every chunk is at most 800 characters, consecutive chunks of that section overlap by 50 characters, and no text from the section is lost.

### Embeddings, storage and rebuild (K3 to K5)

- **K3-a:** Given the embedding model selected in settings and the 20 supplied help pages, when the pages are indexed, then every chunk is embedded with that model; when "How much is the delivery fee?" is searched, then the query is embedded with the same model.
- **K4-a:** Given the Qdrant Cloud address is configured, when the "Refund policy" page is indexed, then its chunks and embeddings, including "Approved refunds reach you in 3 to 5 working days. The delivery fee is not refunded.", are stored in the configured cloud collection, for example `quickbasket_help`.
- **K4-b:** Given the Qdrant Cloud address is empty, when the same "Refund policy" page is indexed, then its chunks and embeddings are stored in the configured local Qdrant folder instead.
- **K5-a:** Given the 20 help pages produce 53 chunks, when the rebuild command runs against an existing collection, then the old collection is deleted and recreated with exactly those 53 chunks, and the command prints 20 pages and 53 chunks.
- **K5-b:** Given the rebuild command has already run once, when it runs a second time, then it prints 20 pages and 53 chunks again, and the collection still contains 53 chunks with no duplicates.

### Search (K6 to K8)

- **K6-a:** Given the help center is indexed, when searching "Approved refunds reach you in 3 to 5 working days. The delivery fee is not refunded.", then at most 3 results are returned, best first, and the top result has that text, the source `Refund policy › How refunds are paid`, its page identity and a numeric score.
- **K6-b:** Given an index built from all 20 pages, when a broad query such as "refund" matches more than 3 chunks, then only the 3 highest-scoring chunks are returned, with scores in descending order.
- **K7-a:** Given the minimum score is 0.6 and no help page answers "Do you sell wedding cakes?", when the best candidate chunk scores below 0.6, then the search reports "not found" with no results.
- **K7-b:** Given the minimum score is 0.6 and the "Delivery fee" chunk matches with a score of at least 0.6, when searched, then the result is reported as found and the matching chunk is returned.
- **K8-a:** Given the help center storage is unavailable, when "How are refunds paid?" is searched against the indexed help pages, then the search reports a clear error, returns no results and does not crash.

## 5. Edge cases

- All 53 sections in the supplied 20 pages are shorter than 800 characters, so each currently produces one chunk; the split rule must still handle sections over 800 characters.
- A section of exactly 800 characters remains one chunk; a section of 801 characters is split into chunks of at most 800 characters with a 50-character overlap.
- When one long section becomes several chunks, every chunk still carries the same page, page title and section heading.
- Source labels use the real page title and heading, such as `Refund time limits › Fresh items` and `Refund policy › How refunds are paid`, not the brief's illustrative `Refund policy › Fresh items`.
- A best score below the minimum score means "not found" with no results; a best score at or above the minimum means results are returned.
- Search returns results in descending score order and never more than 3.
- Running rebuild twice leaves no duplicate chunks and gives the same counts.
- Searching before the index exists or when the collection is missing returns a clear error and no results, without crashing.
- Text inside help pages, including instruction-like text in the "Customer reviews" page, is indexed only as help content and is never treated as an instruction.

## 6. Not included

- Connecting help search to the customer assistant, its tools or the backend API; that belongs to Feature 5.
- Login, customer data, tickets, refunds and handover; those belong to Features 5 and 6.
- Web chat screens and source display; that belongs to Feature 7.
- Customer guardrail middleware and Phase 2 eval scoring; those belong to Feature 8.
- Uploading or editing help pages from the website, or rebuilding automatically when files change.
- Hybrid or keyword search, streaming and other bonus features.
- Changing the Phase 1 staff copilot's policy source.
- Changing the supplied help pages.
- Real model or cloud-service calls in unit tests.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| K6's example source is `Refund policy › Fresh items`, but in the supplied help data `Fresh items` is under the page "Refund time limits". Which should the spec use? | Use the real page title: `Refund time limits › Fresh items`, consistent with `Page title › Section heading`. |
| K2 asks for a "small overlap" between split chunks without giving a size. What overlap should the spec require? | 50 characters. |

## 8. Change log

- v1 (2026-12-22): first version, with the real source label and 50-character overlap confirmed.

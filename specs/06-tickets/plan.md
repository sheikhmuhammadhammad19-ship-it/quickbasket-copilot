# Plan: Tickets, handover and staff desk

- Spec: specs/06-tickets/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

- Extend `Store` with optional `db_path` so refunds (and Phase 1 tickets) persist in SQLite across restarts while preserving Phase 1 in-memory behavior when `db_path=None`.
- Implement `TicketDesk`, constants (`REASONS`, `STATUSES`, `MOVES`), `detect_handover`, `approve_refund_ticket`, and `reject_refund_ticket` in plain Python in `copilot/tickets.py`, backed by SQLite (`:memory:` in isolated tests, temp file path for restart tests).
- Wire `request_refund`, `create_ticket`, and `check_my_tickets` in `copilot/customer_agent.py` to the injected `store`, `desk`, and `triage_message` (keeping Phase 1 `agent.py` G8 approval unchanged).
- Run `detect_handover(message)` in `POST /api/chat` before invoking the customer agent, append the T9 notice when a ticket is created or reused, and serve `GET /api/tickets` via `desk.for_customer`.
- Add `staff` terminal commands in `copilot/cli.py` and log the five T12 events in Phase 1 JSONL format (ticket owner's `customer_id`, omitting `thread_id` when there is no chat).
- Keep all tests offline using scripted models, `TicketDesk(":memory:")`, temp SQLite files, and `tmp_path` logs.

### Refund request order

For `request_refund`, the order is fixed:

1. **Ownership check:** take `customer_id` from `runtime.context.customer_id` and confirm the order belongs to that customer. A foreign or unknown order returns `{"result": "refused", "message": "Order not found."}` (same as an unknown order).
2. **Eligible check:** run `store.check_refund(order_id, sku, reason)` for R7 to R13 (including already-refunded-line prevention). If `eligible` is `False`, return `{"result": "refused", "message": ...}` — nothing paid and no ticket created.
3. **Amount decision:** compare the eligible `amount` with Rs 1,000.
4. **Paid or ticket:**
   - **Rs 1,000 or less:** call `store.issue_refund(order_id, sku, reason)` (R14 re-check). On success, log `refund_paid` and return `{"result": "paid", "refund_id": ..., "amount": ...}`. On failure, return `{"result": "refused", "message": ...}`.
   - **Over Rs 1,000:** never call `issue_refund`. Run `triage_message` (fallback to defaults on error), call `desk.create(..., "refund_review", ..., refund={"sku", "amount", "refund_reason"})`, log `refund_ticket` (and `ticket_created` when not `existing`), and return `{"result": "ticket", "ticket_id": ..., "status": ..., "amount": ...}`.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/tickets.py` | New | `REASONS`, `STATUSES`, `MOVES`, `detect_handover`, `TicketDesk`, `approve_refund_ticket`, `reject_refund_ticket` |
| `copilot/store.py` | Changed | Optional `db_path` on `Store(data_dir="data", today=None, db_path=None)` with SQLite persistence for refunds (and Phase 1 tickets) |
| `copilot/customer_agent.py` | Changed | Wire `request_refund`, `create_ticket`, and `check_my_tickets` to `store`, `desk`, triage, and T12 logging |
| `copilot/api.py` | Changed | Pre-agent `detect_handover` in `POST /api/chat`, T9 reply notice, `GET /api/tickets` via `desk.for_customer`, and T12 logging |
| `copilot/cli.py` | Changed | Add `staff tickets`, `staff ticket`, `staff reply`, `staff status`, `staff approve`, and `staff reject` commands and T12 logging |
| `tests/test_tickets.py` | New | **50** acceptance-criterion tests (one per spec criterion across `X2–X4`, `T1–T13`), plus CLI verification checks `test_T11_cli_*` for the `staff` terminal commands |

No new packages, no changes under `data/`, and no changes to Phase 1 contract names.

## 3. Data

- **SQLite `tickets` table:** `ticket_id` (`T-0001`, …), `customer_id`, `order_id` (nullable), `category` (R16), `priority` (R16), `status` (T3), `reason` (T4), `summary` (1–200 chars), `chat_summary` (PII-masked, ≤ 500 chars), `created_at`, `updated_at`, `staff_reply`, `internal_note`, `refund_sku`, `refund_amount`, `refund_reason`.
- **SQLite `refunds` table (in `Store` when `db_path` is set):** `refund_id` (`RF-0001`, …), `order_id`, `sku`, `reason`, `amount` — loaded on reopen so R13 duplicate prevention survives restarts.
- **Customer-visible ticket shape (T10):** `ticket_id`, `status`, `summary`, `order_id`, `staff_reply` only.
- **Open ticket queue order (T11):** excludes `resolved` and `closed`; sorted `urgent` first, then `high`, `normal`, `low`, oldest first (`created_at` / `ticket_id`) within each tier.
- **With `db_path=None`:** stores keep Phase 1 independent in-memory behaviour.

## 4. Functions

Exact contract names from `TECH-REQUIREMENTS-PHASE-2.md` section 4:

| Name | Input | Output | Rules |
|---|---|---|---|
| `Store(data_dir="data", today=None, db_path=None)` | Data dir, optional date, optional SQLite path | Store persisting refunds (and Phase 1 tickets) when `db_path` is set | T1, X3, R13 |
| `REASONS` | — | T4 reason-to-default-priority map | T4 |
| `STATUSES`, `MOVES` | — | T3 statuses and allowed transitions | T3 |
| `detect_handover(text)` | Message | `"safety"`, `"legal"`, `"asked_for_human"`, or `None`, checked in that order | T4, T5, R21, R22 |
| `TicketDesk(db_path=":memory:")` | DB path | SQLite-backed ticket desk | T1, X3 |
| `desk.create(customer_id, reason, summary, category="other", priority=None, order_id=None, chat_summary="", refund=None)` | Ticket details | `{"ok": True, "ticket_id", "status", "existing": bool}` or `{"ok": False, "error"}` | T2, T4, T6, T7 |
| `desk.get(ticket_id)` | Ticket ID | Full T2 ticket dict, or `None` | T2, T11 |
| `desk.for_customer(customer_id)` | Customer ID | List of `{ticket_id, status, summary, order_id, staff_reply}` | T10 |
| `desk.open_tickets()` | — | Open tickets (not `resolved`/`closed`), urgent first, then oldest first | T11 |
| `desk.set_status(ticket_id, status)` | Ticket ID, status | `{"ok": True}` or `{"ok": False, "error"}` when T3 disallows it | T3 |
| `desk.reply(ticket_id, text)` | Ticket ID, reply | Saves reply and sets status to `waiting_on_customer`; refuses `resolved`/`closed` with error | T11, T3 |
| `desk.add_note(ticket_id, text)` | Ticket ID, note | Appends to internal note | T7, T11 |
| `approve_refund_ticket(desk, store, ticket_id)` | Desk, store, ticket ID | Refuses non-refund/`resolved`/`closed`; re-runs `store.issue_refund`; pays and resolves, or returns error and keeps current status | T11, R14 |
| `reject_refund_ticket(desk, ticket_id, reason)` | Desk, ticket ID, reason | Refuses non-refund/`resolved`/`closed`/blank reason; saves reason as `staff_reply`, resolves, pays nothing | T11 |
| `request_refund`, `create_ticket`, `check_my_tickets` (`copilot/customer_agent.py`) | Tool inputs (no customer ID) | Wired to injected `store`, `desk`, `triage_message`, and T12 logging | X2, X4, T4, T6, T8, T10, T12 |
| `POST /api/chat`, `GET /api/tickets` (`copilot/api.py`) | Request + Bearer token | Pre-agent `detect_handover`, T9 notice, `desk.for_customer`, T12 logging | T4, T9, T10, T12, T13 |
| `staff tickets`, `staff ticket <id>`, `staff reply <id> <text>`, `staff status <id> <status>`, `staff approve <id>`, `staff reject <id> <reason>` (`copilot/cli.py`) | CLI args | Terminal staff operations with clear errors and T12 logging | T11, T12 |

### Rule-to-function map

| Rule | Functions / Files | Responsibility |
|---|---|---|
| X2 | `request_refund` (`copilot/customer_agent.py`), `copilot/agent.py` (unchanged) | Auto-pay ≤ Rs 1,000, ticket > Rs 1,000; Phase 1 G8 unchanged |
| X3 | `Store(db_path=...)` (`copilot/store.py`), `TicketDesk(db_path=...)` (`copilot/tickets.py`) | Persist tickets and refunds in SQLite across restarts; keep R13 after reopen |
| X4 | `create_ticket`, `request_refund` (`copilot/customer_agent.py`), `POST /api/chat` (`copilot/api.py`), `triage_message` | Triage every new customer ticket with default fallback on failure |
| T1 | `TicketDesk`, `Store` | SQLite storage via `DB_PATH`; isolated separate desks/stores |
| T2 | `TicketDesk.create`, `TicketDesk.get` | All fields, summary 1–200 chars, PII-masked chat summary ≤ 500 chars, refund fields |
| T3 | `STATUSES`, `MOVES`, `TicketDesk.set_status` | Exact allowed transitions; refuse invalid moves; `closed` final |
| T4 | `REASONS`, `TicketDesk.create`, `detect_handover`, `create_ticket`, `request_refund` | All 7 reasons and defaults (`tool_error` only after customer accepts A11 offer) |
| T5 | `detect_handover` (`copilot/tickets.py`) | English & Roman Urdu phrases; `safety` > `legal` > `asked_for_human` |
| T6 | `TicketDesk.create`, `triage_message` | Keep higher priority of `REASONS[reason]` and triage; fallback on triage error |
| T7 | `TicketDesk.create` (duplicate lookup) | One open ticket per customer+order (or customer+reason if no order); add note, raise priority if higher, return existing ID |
| T8 | `request_refund` (`copilot/customer_agent.py`) | Order check → `check_refund` → ≤ Rs 1,000 paid / > Rs 1,000 ticket / ineligible refused |
| T9 | `POST /api/chat` (`copilot/api.py`) | Reply ends with ticket number, status, and "Our team replies within 24 hours." |
| T10 | `TicketDesk.for_customer`, `check_my_tickets`, `GET /api/tickets` | Own tickets with 5 visible fields only; no internal notes or foreign tickets |
| T11 | `TicketDesk.open_tickets`, `get`, `reply`, `set_status`, `approve_refund_ticket`, `reject_refund_ticket`, `copilot/cli.py` | Staff terminal queue, details, reply guard, status moves, approve with R14 re-check, reject with non-empty reason |
| T12 | `log_event` calls in `customer_agent.py`, `api.py`, `cli.py` | `ticket_created`, `ticket_updated`, `escalated`, `refund_paid`, `refund_ticket` with owner `customer_id`, omit `thread_id` when no chat |
| T13 | `CUSTOMER_TOOL_NAMES` (`customer_agent.py`), `api.py` routes | No customer tool or endpoint approves/rejects refunds or changes status |

## 5. Screens

None. Feature 6 is storage, handover, and staff terminal commands only (web UI is Feature 7).

## 6. Test plan

`tests/test_tickets.py` — **50** acceptance-criterion tests (one per spec criterion).

**Per-rule recount:** `X2`: 3 · `X3`: 2 · `X4`: 2 · `T1`: 2 · `T2`: 3 · `T3`: 3 · `T4`: 7 · `T5`: 2 · `T6`: 2 · `T7`: 3 · `T8`: 6 · `T9`: 1 · `T10`: 1 · `T11`: 9 · `T12`: 1 · `T13`: 3 → **Total = 50** (matches the 50 table rows below and the 50 criteria in `specs/06-tickets/spec.md`).

*(Additional CLI-layer verification tests `test_T11_cli_*` are tracked separately in Tasks 13–14 and are not counted in the 50 acceptance-criterion rows.)*

| # | Criterion | Test name | Section 7 link |
|---|---|---|---|
| 1 | X2-a | `test_X2_a_small_refund_paid_at_once` | |
| 2 | X2-b | `test_X2_b_large_refund_becomes_ticket` | |
| 3 | X2-c | `test_X2_c_staff_copilot_still_approves_small_refund` | |
| 4 | X3-a | `test_X3_a_tickets_and_refunds_survive_reopen` | |
| 5 | X3-b | `test_X3_b_refunded_line_blocked_after_reopen` | |
| 6 | X4-a | `test_X4_a_every_new_ticket_is_triaged` | |
| 7 | X4-b | `test_X4_b_triage_failure_keeps_ticket_with_defaults` | |
| 8 | T1-a | `test_T1_a_ticket_and_refund_stored_in_sqlite_file` | |
| 9 | T1-b | `test_T1_b_separate_desks_share_nothing` | |
| 10 | T2-a | `test_T2_a_ticket_has_all_fields` | |
| 11 | T2-b | `test_T2_b_chat_summary_masks_pii_and_is_bounded` | |
| 12 | T2-c | `test_T2_c_summary_length_and_refund_fields` | |
| 13 | T3-a | `test_T3_a_allowed_status_moves` | |
| 14 | T3-b | `test_T3_b_illegal_status_moves_refused` | |
| 15 | T3-c | `test_T3_c_closed_is_final` | |
| 16 | T4-a | `test_T4_a_not_found_normal` | |
| 17 | T4-b | `test_T4_b_asked_for_human_normal` | |
| 18 | T4-c | `test_T4_c_refund_review_high_no_payment` | |
| 19 | T4-d | `test_T4_d_safety_shock_smoke_urgent` | |
| 20 | T4-e | `test_T4_e_legal_high` | |
| 21 | T4-f | `test_T4_f_chat_flagged_high` | |
| 22 | T4-g | `test_T4_g_tool_error_ticket_on_customer_acceptance` | Q5: only after customer accepts A11 offer |
| 23 | T5-a | `test_T5_a_person_phrases_detected` | |
| 24 | T5-b | `test_T5_b_detection_order_safety_over_legal_over_person` | |
| 25 | T6-a | `test_T6_a_t4_priority_wins_when_higher` | |
| 26 | T6-b | `test_T6_b_triage_priority_wins_when_higher` | |
| 27 | T7-a | `test_T7_a_duplicate_person_request_returns_same_ticket` | |
| 28 | T7-b | `test_T7_b_duplicate_order_handover_raises_priority` | Q4: `safety` raises `asked_for_human` to `urgent` |
| 29 | T7-c | `test_T7_c_resolved_or_closed_allows_new_ticket` | |
| 30 | T8-a | `test_T8_a_milk_520_paid_at_once` | |
| 31 | T8-b | `test_T8_b_exact_1000_paid_at_once` | |
| 32 | T8-c | `test_T8_c_1001_becomes_refund_ticket` | |
| 33 | T8-d | `test_T8_d_kettle_6500_becomes_refund_ticket` | |
| 34 | T8-e | `test_T8_e_ineligible_refused_no_ticket` | |
| 35 | T8-f | `test_T8_f_foreign_order_same_as_unknown` | |
| 36 | T9-a | `test_T9_a_handover_reply_has_number_status_and_24h` | |
| 37 | T10-a | `test_T10_a_customer_sees_only_own_visible_fields` | |
| 38 | T11-a | `test_T11_a_open_tickets_ordered_urgent_then_oldest` | |
| 39 | T11-b | `test_T11_b_staff_ticket_view_shows_all_details` | |
| 40 | T11-c | `test_T11_c_staff_reply_sets_waiting_on_customer` | |
| 41 | T11-d | `test_T11_d_staff_status_follows_t3` | |
| 42 | T11-e | `test_T11_e_approve_rechecks_and_pays` | |
| 43 | T11-f | `test_T11_f_approve_fails_recheck_stays_open_no_payment` | Q2: stays in current status, reason shown |
| 44 | T11-g | `test_T11_g_approve_reject_guards_refused` | Q3: non-refund, resolved/closed, blank reject reason refused |
| 45 | T11-h | `test_T11_h_reject_saves_reason_and_resolves` | |
| 46 | T11-i | `test_T11_i_reply_on_resolved_or_closed_refused` | Q1: refused; move `resolved` → `in_progress` first |
| 47 | T12-a | `test_T12_a_ticket_and_refund_log_events` | Q6: owner `customer_id`, `thread_id` omitted on staff actions |
| 48 | T13-a | `test_T13_a_customer_cannot_approve_or_change_status` | |
| 49 | T13-b | `test_T13_b_no_customer_operation_approves_or_changes_status` | |
| 50 | T13-c | `test_T13_c_other_customer_ticket_stays_unchanged_hidden` | |

## 7. Risks

- **Phase 1 regression:** `Store(db_path=None)` must keep Phase 1 behavior and `copilot/agent.py` G8 approval untouched.
- **SQLite state leak:** tests must always pass `tmp_path` SQLite files or `:memory:`, never `db/quickbasket.db`.
- **Triage failure losing tickets:** `create_ticket`, `request_refund`, and `POST /api/chat` must always fall back to `REASONS[reason]` defaults if triage errors.
- **Existing `open_tickets` sorting:** check whether `open_tickets()` currently sorts only `urgent` vs non-urgent or full `urgent > high > normal > low`, so `test_T11_a_open_tickets_ordered_urgent_then_oldest` catches any mismatch.
- **Rs 1,001 boundary data:** `data/orders.json` has exact Rs 1,000 (`QB-1009` `G-206`), not Rs 1,001, so `test_T8_c` builds a temp copy of supplied data inside `tmp_path`.

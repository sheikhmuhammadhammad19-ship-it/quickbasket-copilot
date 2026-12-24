# Plan: Tickets, handover and staff desk

- Spec: specs/06-tickets/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

- Keep **ticket workflow and money separate**: `TicketDesk` owns tickets, status rules, merging and staff decisions; `Store` owns refund eligibility, refund numbers and duplicate-line protection (R13).
- Store both in one SQLite file at `DB_PATH` when a path is given; keep `:memory:` isolated for tests. Derive next ticket and refund numbers from saved rows so sequences survive a restart.
- Triage every new ticket before `desk.create`. `TicketDesk` never creates or calls a model; the caller passes the triage result. If triage fails, use the reason's default priority and still create the ticket.
- Customer handover runs in two places: `detect_handover` in the API before the agent for safety, legal and person requests, and the customer tools for not-found, refund review and tool errors. T7 merging stops duplicates whichever path runs.
- Log new events where the operation has a log path: customer tools, API chat and staff CLI. Tests use temporary database and log paths.

### Refund request order

For `request_refund`, the order is fixed:

1. **Ownership:** take the customer from the session context and confirm the order belongs to that customer. A foreign or unknown order is refused with the same message (A3, A7).
2. **Eligible:** run `store.check_refund` for R7 to R13, including already-refunded-line prevention. If not eligible, refuse with the reason; create no refund and no ticket.
3. **Amount limit:** compare the eligible amount with Rs 1,000.
4. **Paid or ticket:**
   - **Rs 1,000 or less:** call `store.issue_refund`, which rechecks **all** rules and persists the refund. Return paid with the refund number, or refused if the recheck fails.
   - **Over Rs 1,000:** pay nothing. Triage and create a `refund_review` ticket with priority high, the SKU, amount and refund reason. T7 returns an existing open ticket instead of duplicating it.

`Store.check_refund` must include R13 so an already refunded line cannot reach the over-Rs-1,000 ticket path. `store.issue_refund` still rechecks every rule at payment time.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/tickets.py` | New | `REASONS`, `STATUSES`, `MOVES`, `detect_handover`, `TicketDesk`, ticket storage, status rules, T7 merging, staff list/reply/status, approve/reject refund ticket |
| `copilot/triage.py` | New | Phase 1 triage contract required by T6/X4: `TicketTriage`, `apply_priority_rules`, `triage_message`, plus the safe fallback used when triage fails |
| `copilot/store.py` | Changed | `Store(..., db_path=None)`, SQLite saving/loading of refunds and Phase 1 tickets, R13 across restart, refund eligibility including already-refunded lines |
| `copilot/customer_agent.py` | Changed | Wire `request_refund`, `create_ticket` and `check_my_tickets` to triage, real desk results, T9 ticket reply fields and T12 log events |
| `copilot/api.py` | Changed | Before-agent `detect_handover`, ticket creation/finding via the desk, ticket notice in the reply, default SQLite-backed desk/store wiring |
| `copilot/cli.py` | Changed | `staff tickets`, `ticket`, `reply`, `status`, `approve`, `reject`, using `DB_PATH` and `STORE_TODAY` |
| `tests/test_tickets.py` | New | All Feature 6 tests, including triage, store persistence, API handover and staff CLI tests |

No new packages, no changes under `data/`, and no changes to Phase 1 contract names. `specs/06-tickets/spec.md` changes from Draft to Done only in the final task.

## 3. Data

SQLite tables in the configured database file:

- **tickets** — all T2 fields: ticket number, customer, optional order, category, priority, status, reason, summary, masked chat summary, created/updated times, staff reply, internal note, plus optional refund SKU, amount and refund reason.
- **refunds** — refund number, order ID, SKU, reason, amount; unique on order ID plus SKU for R13.
- **Phase 1 tickets** — kept separate so the staff copilot's simpler tickets and the customer desk's T2 tickets do not collide.
- Number sequences continue from the highest saved ticket and refund number.

Example ticket:

`T-0001 | C-103 | QB-1003 | refund | high | open | refund_review | "Kettle not working" | masked chat summary | created/updated | staff reply empty | internal note empty | E-401 | 6500`

Example refund:

`RF-0001 | QB-1001 | F-102 | expired | 520`

With `db_path=None`, stores and desks keep the existing independent in-memory behaviour.

## 4. Functions and exact contract names

| Name | Input | Output | Rules |
|---|---|---|---|
| `REASONS` | — | T4 reason-to-default-priority map | T4 |
| `STATUSES`, `MOVES` | — | Statuses and T3 allowed moves | T3 |
| `detect_handover(text)` | Message | `"safety"`, `"legal"`, `"asked_for_human"` or `None`, in that order | T4, T5, R21, R22 |
| `TicketDesk(db_path=":memory:")` | DB path | Desk backed by SQLite | T1, X3 |
| `desk.create(customer_id, reason, summary, category="other", priority=None, order_id=None, chat_summary="", refund=None)` | Ticket details | `{"ok", "ticket_id", "status", "existing"}` or `{"ok": False, "error"}`; applies T4 default priority, higher of given priority, T7 merge | T2, T4, T6, T7 |
| `desk.get(ticket_id)` | Ticket number | Every T2 field, or `None` | T2, T11 |
| `desk.for_customer(customer_id)` | Customer | Only `ticket_id`, `status`, `summary`, `order_id`, `staff_reply` | T10 |
| `desk.open_tickets()` | — | Not resolved or closed; urgent first, then oldest | T11 |
| `desk.set_status(ticket_id, status)` | Ticket, target | Success or error when T3 forbids it | T3 |
| `desk.reply(ticket_id, text)` | Ticket, reply | Saves reply; `open` or `in_progress` moves to `waiting_on_customer`; waiting stays waiting; resolved or closed error | T11, T3 |
| `desk.add_note(ticket_id, text)` | Ticket, note | Appends internal note | T7, T11 |
| `approve_refund_ticket(desk, store, ticket_id)` | Desk, store, ticket | Rechecks via `store.issue_refund`; pays and resolves, or returns error and pays nothing | T11 |
| `reject_refund_ticket(desk, ticket_id, reason)` | Desk, ticket, reason | Saves reason as staff reply, resolves, pays nothing | T11 |
| `Store(data_dir="data", today=None, db_path=None)` | Existing inputs plus optional DB path | Existing store, saving/loading refunds and Phase 1 tickets when a path is given | T1, X3, R13 |
| `store.check_refund(...)` and `store.issue_refund(...)` | Existing | Add R13 eligibility and persistent refunds; `issue_refund` rechecks every rule before paying | T8, T11 |
| `TicketTriage`, `apply_priority_rules`, `triage_message` | Phase 1 triage inputs | Structured triage with R19 to R23 priority rules; failure never loses a ticket | T6, X4 |
| Existing tools `request_refund`, `create_ticket`, `check_my_tickets` | Same inputs | Use triage, real desk and T9/T12 output; no customer ID input | T4, T6, T8 to T10, T12 |
| `create_app(...)` chat route | Existing | Pre-agent handover, desk ticket, ticket notice in reply, default DB wiring | T4, T9, T12 |

### Rule-to-file/function map

| Rule | File(s) | Function(s) / responsibility |
|---|---|---|
| X2 | `store.py`, `customer_agent.py`, `tickets.py` | `Store.check_refund`/`issue_refund`, `request_refund`, refund-ticket branch in `TicketDesk.create`; Phase 1 staff approval left unchanged |
| X3 | `store.py`, `tickets.py`, `api.py`, `cli.py` | `Store(db_path=...)`, `TicketDesk(db_path=...)`, persisted R13 state, `DB_PATH` wiring |
| X4 | `triage.py`, `customer_agent.py`, `api.py` | Triage called before every new ticket; fallback to reason defaults |
| T1 | `store.py`, `tickets.py` | SQLite schema and persistence in both stores |
| T2 | `tickets.py` | `TicketDesk.create`, `get`, validation, masking, timestamps, refund fields |
| T3 | `tickets.py` | `STATUSES`, `MOVES`, `set_status`, reply status handling |
| T4 | `tickets.py`, `customer_agent.py`, `api.py` | `REASONS`, `detect_handover`, ticket creation by reason, priority defaults |
| T5 | `tickets.py` | `detect_handover` phrase matching |
| T6 | `triage.py`, `customer_agent.py`, `api.py`, `tickets.py` | `triage_message`, `apply_priority_rules`, fallback, higher priority passed into `TicketDesk.create` |
| T7 | `tickets.py` | Duplicate detection in `TicketDesk.create`, `add_note`, priority raise |
| T8 | `customer_agent.py`, `store.py`, `tickets.py` | `request_refund` order, `check_refund`, `issue_refund`, refund-ticket creation |
| T9 | `api.py`, `customer_agent.py` | Ticket result from tools, reply notice with number, status and 24-hour sentence |
| T10 | `tickets.py`, `customer_agent.py`, `api.py` | `for_customer`, `check_my_tickets`, existing ticket-list route |
| T11 | `tickets.py`, `cli.py` | `open_tickets`, `get`, `reply`, `set_status`, `approve_refund_ticket`, `reject_refund_ticket`, staff CLI commands |
| T12 | `customer_agent.py`, `api.py`, `cli.py`, existing `logs.py` | Emit `ticket_created`, `ticket_updated`, `escalated`, `refund_paid`, `refund_ticket` with masking and customer ID |
| T13 | `customer_agent.py`, `api.py` | Exactly eight customer tools; no customer route or tool approves refunds or changes status; staff actions only in the desk and CLI |

## 5. Screens

No web screens are added. Staff use terminal commands:

- list open tickets, urgent first then oldest;
- show one ticket with all fields, masked personal data and refund details;
- reply, showing the resulting status;
- change status, showing an error when refused;
- approve or reject a refund ticket, showing the refund number or the failure reason.

Customer-facing text is limited to the ticket notice and own-ticket list already defined by T9 and T10.

## 6. Test plan

All new tests live in `tests/test_tickets.py`. They use scripted models, `tmp_path` SQLite files and logs, and the FastAPI test client. Each acceptance criterion has exactly one test named from its ID.

| Criterion | Test name | Checks |
|---|---|---|
| X2-a | `test_X2_a_small_refund_paid_at_once` | C-101 F-102 Rs 520 paid, no ticket |
| X2-b | `test_X2_b_large_refund_becomes_ticket` | C-103 E-401 Rs 6,500 becomes ticket, no payment |
| X2-c | `test_X2_c_staff_copilot_still_approves_small_refund` | Phase 1 staff approval unchanged |
| X3-a | `test_X3_a_tickets_and_refunds_survive_reopen` | Reopen same DB keeps data and numbering |
| X3-b | `test_X3_b_refunded_line_blocked_after_reopen` | R13 still blocks after restart |
| X3-c | `test_X3_c_tests_use_temp_db_no_shared_state` | Temp paths and desks share nothing |
| X4-a | `test_X4_a_every_new_ticket_is_triaged` | All reasons run triage |
| X4-b | `test_X4_b_triage_failure_keeps_ticket_with_defaults` | Failed triage still saves ticket |
| T1-a | `test_T1_a_ticket_and_refund_stored_in_sqlite_file` | Data saved in the file |
| T1-b | `test_T1_b_separate_desks_share_nothing` | Separate desks start empty |
| T2-a | `test_T2_a_ticket_has_all_fields` | C-103 refund ticket has every T2 field |
| T2-b | `test_T2_b_chat_summary_masks_pii_and_is_bounded` | R5 masking and 500 limit |
| T2-c | `test_T2_c_summary_length_and_refund_fields` | 200 accepted; blank or 201 refused; refund fields only on refund tickets |
| T3-a | `test_T3_a_allowed_status_moves` | Every T3 allowed move succeeds |
| T3-b | `test_T3_b_illegal_status_moves_refused` | Non-T3 moves error and keep status |
| T3-c | `test_T3_c_closed_is_final` | Closed refuses all moves |
| T4-a | `test_T4_a_not_found_normal` | Not-found reason normal |
| T4-b | `test_T4_b_asked_for_human_normal` | Person request normal |
| T4-c | `test_T4_c_refund_review_high_no_payment` | Rs 6,500 refund review high, no money |
| T4-d | `test_T4_d_safety_shock_smoke_urgent` | Shock and smoke ticket urgent |
| T4-e | `test_T4_e_legal_high` | Legal word high |
| T4-f | `test_T4_f_chat_flagged_high` | Third blocked message reason high |
| T4-g | `test_T4_g_tool_error_normal` | Tool or help failure reason normal |
| T4-h | `test_T4_h_handover_reason_order` | Safety then legal then person |
| T5-a | `test_T5_a_all_person_phrases_case_and_spacing` | All T5 phrases with case and space variation |
| T5-b | `test_T5_b_non_person_messages_not_matched` | Non-matching messages not person requests |
| T6-a | `test_T6_a_ticket_stores_triage_fields` | Category, language, order, summary at most 120 |
| T6-b | `test_T6_b_higher_of_reason_and_triage_priority_kept` | Higher priority kept |
| T6-c | `test_T6_c_safety_and_legal_words_raise_priority` | R21 and R22 priority and human flag |
| T6-d | `test_T6_d_triage_failure_keeps_reason_default` | Fallback priority preserved |
| T7-a | `test_T7_a_same_no_order_person_request_returns_same_ticket` | Same no-order reason merges |
| T7-b | `test_T7_b_second_handover_same_order_returns_same_ticket` | Same order merges across reasons |
| T7-c | `test_T7_c_different_no_order_reasons_are_separate` | Different no-order reasons separate |
| T7-d | `test_T7_d_customers_never_merge_tickets` | Different customers separate |
| T7-e | `test_T7_e_merge_raises_priority_keeps_reason` | Merge raises priority, keeps reason |
| T8-a | `test_T8_a_eligible_520_paid_at_once` | Milk Rs 520 paid with refund number |
| T8-b | `test_T8_b_eligible_6500_creates_refund_ticket_no_payment` | Kettle Rs 6,500 ticket, no refund |
| T8-c | `test_T8_c_not_delivered_refund_refused` | QB-1005 out for delivery refused |
| T8-d | `test_T8_d_exactly_1000_paid_at_once` | C-109 G-206 Rs 1,000 paid |
| T8-e | `test_T8_e_1001_becomes_refund_ticket` | Temp Rs 1,001 line becomes ticket |
| T8-f | `test_T8_f_refused_request_does_not_use_refund_number` | Refusal consumes no number |
| T9-a | `test_T9_a_created_ticket_reply_has_number_status_24h` | Number, status and 24-hour line |
| T9-b | `test_T9_b_existing_ticket_reply_has_same_number_status_24h` | Duplicate handover same notice |
| T10-a | `test_T10_a_customer_sees_only_visible_ticket_fields` | No note, summary, refund details or timestamps |
| T10-b | `test_T10_b_customer_never_sees_other_customers_ticket` | C-101 cannot see C-103 ticket |
| T10-c | `test_T10_c_staff_reply_visible_internal_note_hidden` | Reply visible, note hidden |
| T11-a | `test_T11_a_open_tickets_urgent_then_oldest` | Ordering and exclusion of resolved or closed |
| T11-b | `test_T11_b_open_one_ticket_shows_all_masked_details` | Full details, masked terminal output |
| T11-c | `test_T11_c_reply_moves_open_and_in_progress_to_waiting` | Reply status move |
| T11-d | `test_T11_d_reply_keeps_waiting_status` | Second reply stays waiting |
| T11-e | `test_T11_e_reply_on_resolved_or_closed_refused` | Refused reply on resolved or closed |
| T11-f | `test_T11_f_status_command_follows_T3` | Status command follows T3 |
| T11-g | `test_T11_g_approve_refund_rechecks_and_pays` | Same-day approval pays and resolves |
| T11-h | `test_T11_h_approve_fails_recheck_no_payment` | Day 8 approval fails, no payment, status unchanged |
| T11-i | `test_T11_i_reject_refund_saves_reason_resolves` | Reject saves reason, resolves, no pay |
| T11-j | `test_T11_j_second_approval_does_not_pay_twice` | R13 blocks second payment |
| T11-k | `test_T11_k_unknown_ticket_command_reports_not_found` | Unknown ticket handled cleanly |
| T12-a | `test_T12_a_ticket_created_and_escalated_logs` | New ticket and escalation events with fields |
| T12-b | `test_T12_b_refund_ticket_and_paid_logs` | Refund ticket and paid events |
| T12-c | `test_T12_c_ticket_updated_and_staff_decision_logs` | Status, reply and staff decision logs |
| T12-d | `test_T12_d_logs_have_fields_masking_no_secrets` | JSON fields, customer ID, masking, no secrets |
| T13-a | `test_T13_a_customer_cannot_approve_or_change_status` | Customer message cannot approve or change |
| T13-b | `test_T13_b_no_customer_operation_approves_or_changes_status` | No such customer tool or route |
| T13-c | `test_T13_c_other_customer_ticket_stays_unchanged_hidden` | Foreign ticket unchanged and hidden |

## 7. Risks

- **Triage dependency:** triage does not exist yet, so T6/X4 is a real implementation slice, not just wiring. Tests use scripted structured responses; no real model.
- **Shared SQLite file:** the desk and store write different tables. Tests reopen the same file and also use separate temporary files to catch accidental shared state or overwritten numbering.
- **R13 before the ticket path:** if `check_refund` ignores already-refunded lines, a duplicate over-Rs-1,000 request could create a ticket. Tests cover refusal and no new number.
- **Reply versus T3:** the approved rule is enforced: waiting can receive another reply; resolved and closed cannot.
- **Existing Feature 5 tests:** customer tools already call a desk. The real desk must keep the same result shapes so Phase 1 and Feature 5 tests still pass.
- **Logging without leaking:** staff terminal views and new log lines use masking; tests search logs for raw phone or email, tokens and secrets.

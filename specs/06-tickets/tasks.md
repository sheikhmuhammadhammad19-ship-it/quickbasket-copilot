# Tasks: Tickets, handover and staff desk

- Plan: specs/06-tickets/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.
> Feature 5 ended at task 23; Feature 6 tasks restart at 1.

- [ ] 1 (X3, T1) Write `test_X3_a`, `test_X3_b`, `test_T1_a`, `test_T1_b` in `tests/test_tickets.py` (red, 4 criteria). | Files: tests/test_tickets.py | Done when: all four exist and fail before SQLite persistence is present.

- [ ] 2 (X3, T1) Implement `Store(db_path=...)` SQLite persistence in `copilot/store.py` and `TicketDesk(db_path=...)` schema/isolation in `copilot/tickets.py` (green). | Files: copilot/store.py, copilot/tickets.py | Done when: all four X3/T1 tests pass.

- [ ] 3 (T2, T3) Write `test_T2_a`–`T2_c`, `test_T3_a`–`T3_c` in `tests/test_tickets.py` (red, 6 criteria). | Files: tests/test_tickets.py | Done when: all six exist and fail until fields and T3 moves are implemented.

- [ ] 4 (T2, T3) Implement `STATUSES`, `MOVES`, `TicketDesk.create`, `get`, `set_status`, `add_note`, `for_customer`, and `open_tickets` in `copilot/tickets.py` (green). | Files: copilot/tickets.py | Done when: all six T2/T3 tests pass.

- [ ] 5 (T4, T5, T6, T7, X4) Write `test_T4_a`–`T4_g` (incl. `test_T4_g_tool_error_ticket_on_customer_acceptance`), `test_T5_a`–`T5_b`, `test_T6_a`–`T6_b`, `test_T7_a`–`T7_c` (incl. `test_T7_b_duplicate_order_handover_raises_priority`), and `test_X4_a`–`X4_b` (red, 16 criteria). | Files: tests/test_tickets.py | Done when: all 16 exist and fail before handover/triage/duplicate logic is complete.

- [ ] 6 (T4, T5, T6, T7, X4) Implement `REASONS`, `detect_handover`, duplicate merging with priority escalation, and triage fallback in `copilot/tickets.py` (green). | Files: copilot/tickets.py | Done when: all 16 T4, T5, T6, T7, and X4 tests pass.

- [ ] 7 (X2, T8) Write `test_X2_a`–`X2_c` and `test_T8_a`–`T8_f` in `tests/test_tickets.py` (red, 9 criteria). | Files: tests/test_tickets.py | Done when: all nine exist and fail before refund routing matches T8/X2.

- [ ] 8 (X2, T8, T10) Wire `request_refund`, `create_ticket`, and `check_my_tickets` in `copilot/customer_agent.py` with check → amount → paid/ticket order, triage fallback, and ownership checks (green). | Files: copilot/customer_agent.py | Done when: all nine X2/T8 tests pass and Phase 1 G8 remains unchanged.

- [ ] 9 (T9, T10, T13) Write `test_T9_a`, `test_T10_a`, `test_T13_a`–`T13_c` in `tests/test_tickets.py` (red, 5 criteria). | Files: tests/test_tickets.py | Done when: all five exist and cover pre-agent handover, T9 notice, customer visibility, and authorization.

- [ ] 10 (T9, T10, T13) Wire pre-agent `detect_handover`, T9 reply notice, and `GET /api/tickets` in `copilot/api.py` (green). | Files: copilot/api.py | Done when: all five T9, T10, and T13 tests pass.

- [ ] 11 (T11) Write `test_T11_a`–`T11_i` (incl. `test_T11_f_approve_fails_recheck_stays_open_no_payment`, `test_T11_g_approve_reject_guards_refused`, `test_T11_i_reply_on_resolved_or_closed_refused`) in `tests/test_tickets.py` (red, 9 criteria). | Files: tests/test_tickets.py | Done when: all nine exist and cover all T11 desk behaviors and Section 7 guards.

- [ ] 12 (T11) Implement `reply` guard, `open_tickets` ordering, `approve_refund_ticket`, and `reject_refund_ticket` in `copilot/tickets.py` (green). | Files: copilot/tickets.py | Done when: all nine T11 desk-level tests pass.

- [ ] 13 (T11 — Staff CLI tests) Write `test_T11_cli_*` tests in `tests/test_tickets.py` (`test_T11_cli_tickets_order`, `test_T11_cli_ticket_details`, `test_T11_cli_reply_and_guards`, `test_T11_cli_status_moves`, `test_T11_cli_approve_and_reject`, `test_T11_cli_unknown_ticket`) (red). | Files: tests/test_tickets.py | Done when: all `test_T11_cli_*` tests exist and fail before the `staff` CLI commands are wired.

- [ ] 14 (T11 — Staff desk CLI) Implement `staff tickets`, `staff ticket`, `staff reply`, `staff status`, `staff approve`, and `staff reject` commands in `copilot/cli.py` (green). | Files: copilot/cli.py | Done when: all `test_T11_cli_*` tests pass with clear errors on unknown IDs, disallowed moves, or refused replies/approvals/rejections.

- [ ] 15 (T12) Write `test_T12_a_ticket_and_refund_log_events` in `tests/test_tickets.py` (red, 1 criterion — checks all five event names, owner `customer_id`, omitted `thread_id` on staff actions, masking, no tokens/keys). | Files: tests/test_tickets.py | Done when: `test_T12_a_ticket_and_refund_log_events` exists and fails if any event or field is missing.

- [ ] 16 (T12 — `customer_agent`) Emit `refund_paid`, `refund_ticket`, `ticket_created`, and `escalated` log events with `customer_id` and `thread_id` in `copilot/customer_agent.py`. | Files: copilot/customer_agent.py | Done when: tool-level assertions in `test_T12_a_ticket_and_refund_log_events` pass with masked fields and no tokens/keys.

- [ ] 17 (T12 — `api`) Emit `ticket_created` and `escalated` log events with `customer_id` and `thread_id` for pre-agent handover in `copilot/api.py`. | Files: copilot/api.py | Done when: API handover assertions in `test_T12_a_ticket_and_refund_log_events` pass with masked fields and no tokens/keys.

- [ ] 18 (T12 — `cli`) Emit `ticket_updated` (and approve/reject decision details) with ticket owner's `customer_id` and `thread_id` omitted in `copilot/cli.py`. | Files: copilot/cli.py | Done when: `test_T12_a_ticket_and_refund_log_events` passes in full.

- [ ] 19 (X2–X4, T1–T13) Run `uv run pytest tests/test_tickets.py -q`, then full offline `uv run pytest -q`, and mark spec status complete only when green. | Files: specs/06-tickets/spec.md | Done when: all 50 acceptance-criterion tests, all `test_T11_cli_*` tests, and all existing Phase 1, Feature 4, and Feature 5 tests pass offline.

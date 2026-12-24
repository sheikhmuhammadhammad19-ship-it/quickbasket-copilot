# Tasks: Tickets, handover and staff desk

- Plan: specs/06-tickets/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (T1, X3) Write `test_T1_a`, `test_T1_b`, `test_X3_a`, `test_X3_b`, `test_X3_c` in `tests/test_tickets.py`, using temporary SQLite paths. | Files: tests/test_tickets.py | Done when: all five tests exist and fail because persistence is missing.
- [x] 2 (T1, X3) Create the SQLite-backed ticket and store persistence foundation, tables and numbering; keep `db_path=None` in-memory. | Files: copilot/tickets.py, copilot/store.py | Done when: the five T1/X3 tests pass.
- [x] 3 (T2, T3) Write `test_T2_a` to `test_T2_c` and `test_T3_a` to `test_T3_c`. | Files: tests/test_tickets.py | Done when: all six tests exist and fail because fields and status rules are missing.
- [x] 4 (T2, T3) Implement T2 fields, summary and chat-summary validation and masking, timestamps, refund fields, `STATUSES`, `MOVES` and `set_status`. | Files: copilot/tickets.py | Done when: the six T2/T3 tests pass.
- [x] 5 (T4, T5) Write `test_T4_a` to `test_T4_h` and `test_T5_a` to `test_T5_b`. | Files: tests/test_tickets.py | Done when: all ten tests exist and fail because handover detection is missing.
- [x] 6 (T4, T5) Implement `REASONS` and `detect_handover` with safety, legal and person order, whole-word R21/R22 matching and T5 phrases. | Files: copilot/tickets.py, copilot/triage.py | Done when: the ten T4/T5 tests pass.
- [x] 7 (X4, T6) Write `test_X4_a`, `test_X4_b` and `test_T6_a` to `test_T6_d` using scripted triage results and a failing triage fake. | Files: tests/test_tickets.py | Done when: all six tests exist and fail because triage is missing.
- [x] 8 (X4, T6) Implement `TicketTriage`, `apply_priority_rules`, `triage_message` and the fallback wrapper; merge triage priority with reason priority through `TicketDesk.create`. | Files: copilot/triage.py, copilot/tickets.py | Done when: the six X4/T6 tests pass.
- [x] 9 (T7) Write `test_T7_a` to `test_T7_e`. | Files: tests/test_tickets.py | Done when: all five tests exist and fail because duplicate merging is missing.
- [x] 10 (T7) Implement one-open-ticket lookup, note append, same-number return, priority raise and original-reason retention. | Files: copilot/tickets.py | Done when: the five T7 tests pass.
- [ ] 11 (X2, T8) Write `test_X2_a` to `test_X2_c` and `test_T8_a` to `test_T8_f`, including Rs 1,000, temporary Rs 1,001 and the Phase 1 approval regression. | Files: tests/test_tickets.py | Done when: all nine tests exist and fail where refund persistence or flow is missing.
- [ ] 12 (X2, T8) Add R13 to refund eligibility, persist refunds in `Store`, and update `request_refund` to follow ownership, eligibility, amount limit, then paid or triage-created ticket. | Files: copilot/store.py, copilot/customer_agent.py | Done when: the nine X2/T8 tests pass.
- [ ] 13 (T9, T10) Write `test_T9_a`, `test_T9_b` and `test_T10_a` to `test_T10_c`. | Files: tests/test_tickets.py | Done when: all five tests exist and fail because customer-visible views or ticket notices are incomplete.
- [ ] 14 (T4, T9, T10) Implement `for_customer` trimming, reply and tool ticket notice, and API pre-agent handover with triage and default DB-backed desk/store. | Files: copilot/tickets.py, copilot/customer_agent.py, copilot/api.py | Done when: the five T9/T10 tests and the API handover path pass.
- [ ] 15 (T11) Write `test_T11_a` to `test_T11_f` for list order, full details, reply rules and status command. | Files: tests/test_tickets.py | Done when: all six tests exist and fail because desk operations are missing.
- [ ] 16 (T11) Implement `open_tickets`, `get`, `reply` and wire `set_status`; enforce waiting, resolved and closed reply behavior. | Files: copilot/tickets.py | Done when: the six T11 a-f tests pass.
- [ ] 17 (T11) Write `test_T11_g` to `test_T11_k` for approve, failed recheck, reject, double approval and unknown ticket. | Files: tests/test_tickets.py | Done when: all five tests exist and fail because approval and rejection are missing.
- [ ] 18 (T11) Implement `approve_refund_ticket` and `reject_refund_ticket`; approval always calls `store.issue_refund` and only resolves on success. | Files: copilot/tickets.py | Done when: the five T11 g-k tests pass.
- [ ] 19 (T12) Write `test_T12_a`, `test_T12_b` and `test_T12_d` with temporary log paths. | Files: tests/test_tickets.py | Done when: all three tests exist and fail because new events are missing.
- [ ] 20 (T12) Emit `ticket_created`, `escalated`, `refund_ticket` and `refund_paid` from customer tools and the API chat handover, with masking and customer ID. | Files: copilot/customer_agent.py, copilot/api.py | Done when: the three T12 tests pass.
- [ ] 21 (T13) Write `test_T13_a` to `test_T13_c`, including the customer tool list and absence of staff routes. | Files: tests/test_tickets.py | Done when: all three tests exist; confirm they pass only through the absence of any customer approval or status operation.
- [ ] 22 (T13) Verify and harden the customer surface: exactly eight tools, no staff operation exposed, foreign ticket unchanged and hidden. | Files: copilot/customer_agent.py, copilot/api.py | Done when: the three T13 tests pass.
- [ ] 23 (T11, T12) Write `test_T12_c_ticket_updated_and_staff_decision_logs` and terminal-command tests for listing, opening, replying, status change, approve and reject. | Files: tests/test_tickets.py | Done when: these tests exist and fail because the `staff` commands are missing.
- [ ] 24 (T11, T12) Implement the staff terminal commands `staff tickets`, `ticket`, `reply`, `status`, `approve` and `reject` using the saved database; log updates and staff decisions. | Files: copilot/cli.py | Done when: T12-c passes and all staff command tests pass.
- [ ] 25 (T1 to T13, X2 to X4) Run `uv run pytest`, confirm all Feature 6 tests and existing Phase 1/Feature 4/5 tests pass offline, check no data or secret changes, and set the spec status to Done. | Files: specs/06-tickets/spec.md | Done when: the full suite is green and all 64 criterion tests are present.

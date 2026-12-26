# Tasks: Customer agent and backend

- Plan: specs/05-customer-agent/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (A1) Write `test_A1_a_login_c101_succeeds`, `test_A1_b_login_c103_c105_succeed` and `test_A1_c_wrong_id_and_digits_same_401` in `tests/test_api.py`. | Files: tests/test_api.py | Done when: all three tests exist and fail because customer loading and login are not implemented.

- [ ] 2 (A1) Implement `load_customers`, `check_login`, `create_app` and the login route with one identical wrong-login response. | Files: copilot/customer_agent.py, copilot/api.py | Done when: the three A1 tests pass.

- [ ] 3 (A3-b, A4-a to A4-e) Write `test_A3_b_tool_inputs_have_no_customer_id` and `test_A4_a` through `test_A4_e` in `tests/test_customer_agent.py`. | Files: tests/test_customer_agent.py | Done when: all six tests exist and fail because the agent and tools are missing.

- [ ] 4 (A3-b, A4-a to A4-e) Implement `CustomerContext`, `CUSTOMER_TOOL_NAMES`, agent construction and the `search_help`, `get_my_orders`, `get_order` and `find_products` tools. Customer ID comes only from runtime context. | Files: copilot/customer_agent.py | Done when: all six tests pass.

- [ ] 5 (A4-f to A4-i, A7-a, A7-b) Write `test_A4_f` through `test_A4_i`, `test_A7_a` and `test_A7_b`. | Files: tests/test_customer_agent.py | Done when: all six tests exist and fail because refund/ticket tools and ownership guards are missing.

- [ ] 6 (A4-f to A4-i, A7-a, A7-b) Implement `check_refund`, `request_refund`, `create_ticket` and `check_my_tickets`, using the injected store and fake desk and giving exact unknown-order responses. | Files: copilot/customer_agent.py | Done when: all six tests pass.

- [ ] 7 (A5-a to A5-f, A7-c) Write `test_A5_a` through `test_A5_f` and `test_A7_c`. | Files: tests/test_customer_agent.py | Done when: all seven tests exist and fail because instructions and reply behaviour are missing.

- [ ] 8 (A5-a to A5-f, A7-c) Add agent instructions for source-only help answers, not-found ticket offer, tool-only order facts, language, QuickBasket-only scope and no other customer details. | Files: copilot/customer_agent.py | Done when: all seven tests pass.

- [ ] 9 (A6-a to A6-c, A9-c) Write `test_A6_a` through `test_A6_c` and `test_A9_c`. | Files: tests/test_customer_agent.py | Done when: all four tests exist and fail because memory and per-message collection are missing.

- [ ] 10 (A6-a to A6-c, A9-c) Implement the checkpointer, thread ID `customer_id:chat_id` and `chat_once` returning the current reply, sources and ticket only. | Files: copilot/customer_agent.py | Done when: all four tests pass.

- [ ] 11 (A2-a to A2-d, A3-a, A3-c, A10-a, A10-b) Write the eight API session and identity tests in `tests/test_api.py`. | Files: tests/test_api.py | Done when: all eight tests exist and fail because token handling and protected routes are missing.

- [ ] 12 (A8-a to A8-d, A9-a, A9-b) Write the health, chat, ticket-list and reply-field tests. | Files: tests/test_api.py | Done when: all six tests exist and fail because the routes and fields are missing.

- [ ] 13 (A10-c, A12-a to A12-d) Write the CORS and logging tests, using `tmp_path` logs. | Files: tests/test_api.py | Done when: all five tests exist and fail because CORS and logging are missing.

- [ ] 14 (A11-a, A11-b) Write the help-failure and tool-failure tests using injected failing search and tool. | Files: tests/test_api.py | Done when: both tests exist and fail because failures are not contained.

- [ ] 15 (A2, A8-a, A8-b, A10-a, A12-a, A12-b) Implement token generation, per-app sessions, auth dependency, health/login/logout, configured CORS and login logs. | Files: copilot/api.py | Done when: the token, health, logout, CORS and login-log tests that do not need chat or tickets are green.

- [ ] 16 (A2-b, A2-d, A3-a, A3-c, A8-c, A8-d, A9-a, A9-b, A10-b) Wire `POST /api/chat` to `chat_once`, `GET /api/tickets` to `desk.for_customer`, session-only identity and the reply fields. | Files: copilot/api.py | Done when: all remaining A2, A3, A8, A9, A10 and A12 token tests pass.

- [ ] 17 (A11-a, A11-b) Catch search and tool errors and return an apology plus ticket offer without a 500, keeping the app healthy. | Files: copilot/customer_agent.py, copilot/api.py | Done when: both A11 tests pass.

- [ ] 18 (A12-c, A12-d) Add masked chat and tool logs with customer ID, thread ID, status/duration and size limits; ensure tokens never appear. | Files: copilot/customer_agent.py, copilot/api.py | Done when: A12-c and A12-d pass.

- [ ] 19 (A1 to A12) Run the focused new test files, then the full test suite offline, and update the spec status. | Files: specs/05-customer-agent/spec.md | Done when: all 47 new tests and all existing Phase 1 and Feature 4 tests pass, and the spec status is Done.

- [ ] 20 (A5-g, A5-h) Write `test_A5g_everyday_reason_maps_to_r9` and `test_A5h_refund_order_check_then_request` in `tests/test_customer_agent.py` (red). | Files: tests/test_customer_agent.py | Done when: both tests exist and `uv run pytest tests/test_customer_agent.py -q -k "A5g or A5h"` runs and fails (red) before the instruction fix.

- [ ] 21 (A5-g, A5-h) Fix the instructions in `copilot/customer_agent.py` (everyday reason mapping to one R9 reason and refund order, no `create_ticket` for refunds up to Rs 1,000, no "technical problem" unless a tool errors) (green). | Files: copilot/customer_agent.py | Done when: `uv run pytest tests/test_customer_agent.py -q -k "A5g or A5h"` passes.

- [ ] 22 (A9, A11) Write tests covering A9 plain-text reply (no raw list, content blocks or signatures; sources and ticket only when returned by a tool) and A11 no false ticket/refund claim on tool or help failure (red). | Files: tests/test_customer_agent.py, tests/test_api.py | Done when: the new A9 and A11 tests exist and fail (red) before the code fix under `uv run pytest tests/test_customer_agent.py tests/test_api.py -q -k "A9 or A11"`.

- [ ] 23 (A9, A11) Fix `chat_once` plain-text reply extraction, tool-returned sources/ticket handling, tool error handling and API reply fields so A9 and A11 hold (green). | Files: copilot/customer_agent.py, copilot/api.py | Done when: `uv run pytest tests/test_customer_agent.py tests/test_api.py -q -k "A9 or A11"` passes.

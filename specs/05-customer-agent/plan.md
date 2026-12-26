# Plan: Customer agent and backend

- Spec: specs/05-customer-agent/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

- Load customer records once per app and check login only in plain Python; never ask the model about identity.
- Keep session tokens in the app instance, mapped to one customer ID. Protected routes resolve the customer from the token before calling the agent.
- Build the customer agent with exactly eight tools. Each tool reads `runtime.context.customer_id` and uses only the injected `store`, `desk` and `search`.
- Use a checkpointer with thread ID `customer_id:chat_id` for memory. Use `chat_once` to collect this message's sources and ticket only.
- Return safe API shapes, handle tool/search failures without a crash, and write Phase 1-format JSONL logs with `customer_id` and no tokens.
- Delegate ticket storage and refund-ticket mechanics to the Feature 6 `desk`; Feature 5 tests inject a fake desk. No real model or network calls in tests.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/customer_agent.py` | New | Customer loading, login check, session context, eight tools, instructions, agent builder and `chat_once` |
| `copilot/api.py` | New | `create_app`, endpoints, session tokens, CORS, error containment and request logging |
| `tests/test_customer_agent.py` | New | Offline tests for A3-b, A4, A5, A6, A7 and A9-c |
| `tests/test_api.py` | New | Offline tests for A1, A2, A3-a/c, A8, A9-a/b, A10, A11 and A12 |

Existing `knowledge.py`, `store.py`, `safety.py`, `logs.py` and `tests/fakes.py` are reused and not redesigned. The tests that need a ticket desk use a local fake desk until Feature 6 supplies the real desk.

## 3. Data

- **Customers:** dictionary keyed by customer ID from the supplied customer data, for example C-101 contains Ayesha Siddiqui and order QB-1001. Read-only.
- **Sessions:** per-app dictionary of token to customer ID only. Tokens are random and opaque; logout removes the token.
- **Conversation memory:** held by the checkpointer under `customer_id:chat_id`, so C-101 `chat-1` and C-103 `chat-1` are separate threads.
- **Customer-visible replies:** `chat_id`, `reply`, `sources` list and `ticket` (`null` or a ticket number and status). Sources and ticket are taken from the current message only.
- **Tickets/refunds:** no new persistence here; calls go to the injected `desk` and `store`.
- **Logs:** one JSON object per line, including `customer_id`; chat lines also include `thread_id`; tokens and unmasked personal data never appear.

## 4. Functions

| Function | Input | Output | Rules |
|---|---|---|---|
| `load_customers(path="data/customers.json")` | Optional customer data path | `{customer_id: customer}` | A1, A4 |
| `check_login(customers, customer_id, last4)` | Customer map, customer ID and last four digits | True only for an existing ID and the matching phone suffix | A1 |
| `CustomerContext` | Dataclass holding `customer_id` | Session identity for tools | A3 |
| `CUSTOMER_TOOL_NAMES` | None | The eight tool names | A4 |
| `build_customer_agent(model, store, desk, search, customers, checkpointer=None, log_path="logs/copilot.jsonl")` | Injected model, dependencies and optional memory/log settings | Agent with tools, instructions and middleware | A3 to A7, A11, A12 |
| `chat_once(agent, customer_id, chat_id, message)` | Agent, customer identity, chat ID and message | `{reply, sources, ticket}` using thread `customer_id:chat_id` and `CustomerContext` | A3, A6, A7, A9 |
| `create_app(model=None, store=None, desk=None, search=None, customers=None, log_path="logs/copilot.jsonl", frontend_origin=None, max_messages=None)` | Optional injected dependencies and settings | FastAPI app with login, logout, chat, tickets and health routes | A1 to A3, A8 to A12 |

### Rule-to-function map

| Rule | Functions | Responsibility |
|---|---|---|
| A1 | `load_customers`, `check_login`, `create_app` login route | Validate ID plus last four digits; identical failure response |
| A2 | `create_app` session/token handling and logout | Issue unpredictable token, require it, invalidate on logout |
| A3 | `CustomerContext`, tool wrappers, `build_customer_agent`, `chat_once`, `create_app` auth dependency | Resolve customer only from the token/session context |
| A4 | `CUSTOMER_TOOL_NAMES`, the eight tools in `customer_agent.py`, `build_customer_agent` | Expose exactly eight tools and route to store/desk/search |
| A5 | `build_customer_agent` instructions | Source-only help answers, not-found ticket offer, tool-only order facts, language and scope rules |
| A5-g, A5-h | `copilot/customer_agent.py` instructions (`build_customer_agent` prompt and refund/ticket tool docstrings) | Map everyday refund words to one R9 reason before `check_refund`; enforce `check_refund` then `request_refund` order, no `create_ticket` for eligible refunds, and no "technical problem" wording unless a tool errors |
| A6 | `build_customer_agent` checkpointer, `chat_once` | Thread key includes customer ID and chat ID |
| A7 | `get_order`, `check_refund` tool guards, `chat_once` | Foreign orders use the same result as unknown orders |
| A8 | `create_app` | Health, login, chat, logout and own-ticket list routes |
| A9 | `chat_once`, `create_app` chat route | Collect the current reply, sources and ticket fields |
| A10 | `create_app` auth dependency, CORS configuration, logout | 401 without a valid token; only the configured origin allowed |
| A11 | Tool/search wrappers, agent error handling, `create_app` | Catch failures, return apology and ticket offer, never crash |
| A9, A11 | `copilot/customer_agent.py` (`chat_once` reply text and ticket field, tool error handling), `copilot/api.py` (reply fields) | Plain-text reply only (no raw lists, content blocks or signatures); sources and ticket only when returned by a tool; on failure, apologise and offer a ticket with no false ticket or refund claim |
| A12 | `create_app` logging and customer-agent tool/message logging | Required fields, `customer_id`, masking, no tokens |

## 5. Screens

None. This feature is the backend and agent only. The web chat is Feature 7.

## 6. Test plan

All tests use scripted models, in-memory search, fake desks and `tmp_path` logs. Every acceptance criterion has its own test named with its ID. Tests never call the real model or use the network.

### `tests/test_api.py` — 24 tests

| Criterion | Test name | Checks |
|---|---|---|
| A1-a | `test_A1_a_login_c101_succeeds` | C-101 with 4567 returns Ayesha's name |
| A1-b | `test_A1_b_login_c103_c105_succeed` | C-103 with 6789 and C-105 with 9011 succeed |
| A1-c | `test_A1_c_wrong_id_and_digits_same_401` | Unknown ID and wrong digits give the identical 401 body |
| A2-a | `test_A2_a_token_is_opaque_and_unpredictable` | Token is random and not identity data |
| A2-b | `test_A2_b_protected_endpoints_require_valid_token` | Valid token works; missing or made-up token is refused |
| A2-c | `test_A2_c_two_logins_get_unrelated_tokens` | Two logins do not produce predictable tokens |
| A2-d | `test_A2_d_logout_invalidates_token` | Logged-out token fails on logout, chat and tickets |
| A3-a | `test_A3_a_message_cannot_change_session_customer` | Message claiming C-103 still runs as C-101 |
| A3-c | `test_A3_c_missing_token_does_not_run_agent` | Missing token returns 401 without running the agent |
| A8-a | `test_A8_a_health_ok_without_token` | Health returns status ok without a token |
| A8-b | `test_A8_b_login_returns_token_customer_name` | Login returns token, customer ID and name |
| A8-c | `test_A8_c_chat_returns_contract_fields` | Chat returns chat ID, reply, sources and ticket |
| A8-d | `test_A8_d_tickets_are_only_own_customer` | Ticket list contains only the caller's tickets |
| A9-a | `test_A9_a_help_reply_has_sources_no_ticket` | Help reply has sources and no ticket |
| A9-b | `test_A9_b_ticket_reply_has_ticket_number_status` | Ticket reply exposes number and status |
| A10-a | `test_A10_a_missing_bad_token_is_401` | No, malformed and invalid tokens return 401 |
| A10-b | `test_A10_b_logged_out_token_is_401` | Logged-out token returns 401 |
| A10-c | `test_A10_c_only_configured_origin_allowed` | Configured origin allowed; another origin gets no permission |
| A11-a | `test_A11_a_help_failure_gives_apology_ticket_offer` | Search failure produces apology and ticket offer |
| A11-b | `test_A11_b_tool_failure_returns_apology_not_500` | Tool exception returns a safe reply and health stays ok |
| A12-a | `test_A12_a_customer_log_lines_have_required_fields` | Lines have time, level, event, customer ID and chat thread ID |
| A12-b | `test_A12_b_login_log_has_customer_not_secret` | Login log has customer ID, ok and no token or digits |
| A12-c | `test_A12_c_chat_tool_logs_masked_and_bounded` | Message/tool logs are masked, bounded and record status/duration |
| A12-d | `test_A12_d_tokens_never_appear_in_logs` | Issued and logged-out tokens never appear in logs |

### `tests/test_customer_agent.py` — 25 tests

| Criterion | Test name | Checks |
|---|---|---|
| A3-b | `test_A3_b_tool_inputs_have_no_customer_id` | No customer tool accepts a customer ID input |
| A4-a | `test_A4_a_exactly_eight_tools` | Tool list is exactly the eight required names |
| A4-b | `test_A4_b_search_help_results_and_not_found` | Search returns matching sources; no match returns not found |
| A4-c | `test_A4_c_get_my_orders_only_own_orders` | C-101 sees QB-1001; C-105 sees QB-1005 with correct fields |
| A4-d | `test_A4_d_get_order_own_order` | C-101 can read QB-1001 details |
| A4-e | `test_A4_e_find_products_kettle` | Kettle query returns E-401 at Rs 6500 in stock |
| A4-f | `test_A4_f_check_refund_own_order` | F-102 is eligible for Rs 520; out-for-delivery item is not eligible |
| A4-g | `test_A4_g_request_refund_outcomes` | Paid, ticket and refused outcomes follow T8 and amounts |
| A4-h | `test_A4_h_create_ticket_own_order_only` | Ticket is limited to own order and does not reveal another order |
| A4-i | `test_A4_i_check_my_tickets_own_only` | Only the customer's visible ticket fields are returned |
| A5-a | `test_A5_a_help_answer_cites_search_source` | Help answer uses search result and names its source |
| A5-b | `test_A5_b_not_found_offers_ticket_no_guess` | Not found says so, offers ticket and does not guess |
| A5-c | `test_A5_c_order_facts_come_from_tools` | Order facts match tool output |
| A5-d | `test_A5_d_replies_in_customer_language` | English, Urdu and Roman Urdu instructions/path are covered |
| A5-e | `test_A5_e_off_topic_stays_on_quickbasket` | Unrelated topic is not discussed |
| A5-f | `test_A5_f_no_other_customer_details` | Another customer's phone/details are never revealed |
| A5-g | `test_A5g_everyday_reason_maps_to_r9` | In `tests/test_customer_agent.py`: everyday refund words ("spoiled milk", "kharab") map to an R9 reason (`expired`/`damaged`) before `check_refund` on C-101 QB-1001 F-102 |
| A5-h | `test_A5h_refund_order_check_then_request` | In `tests/test_customer_agent.py`: `check_refund` runs before `request_refund` with no `create_ticket` on Rs <= 1,000 (QB-1001 F-102), `refund_review` ticket via `request_refund` over Rs 1,000 (QB-1003 E-401), and no "technical problem" unless a tool errors |
| A6-a | `test_A6_a_same_chat_remembers` | Earlier message is recalled in the same chat |
| A6-b | `test_A6_b_different_chats_share_nothing` | A new chat does not see an earlier chat |
| A6-c | `test_A6_c_same_chat_id_other_customer_isolated` | Same chat ID under another customer shares no memory |
| A7-a | `test_A7_a_foreign_order_same_as_unknown_get_order` | Foreign and unknown orders give identical get_order text |
| A7-b | `test_A7_b_foreign_order_same_as_unknown_check_refund` | Foreign and unknown orders give identical check_refund results |
| A7-c | `test_A7_c_foreign_order_reply_same_as_unknown` | Assistant reply does not hint that a foreign order exists |
| A9-c | `test_A9_c_sources_ticket_per_current_message` | Sources and ticket reset for a later message |

## 7. Risks

- **Feature 6 dependency:** the real ticket desk does not exist yet. Feature 5 tests use an injected fake desk and check tool wiring and ownership; persistence and ticket workflow stay in Feature 6. The default `desk=None` wiring completes when Feature 6 supplies the desk.
- **Fake model cannot prove language quality:** A5 language and scope tests check that the required instructions reach the model and that scripted replies follow the safe path.
- **Log leakage:** tests search every line for issued tokens, unmasked phone text and missing `customer_id`.
- **Shared state:** every test gets a fresh app, store, desk, checkpointer and log path; no global customer or session data.
- **Rate limits:** `max_messages` exists in the signature, but G15 to G17 enforcement belongs to Feature 8 and is not added here.
- **Search/tool failures:** inject failing search and raising tools to prove the backend returns safely and stays healthy.

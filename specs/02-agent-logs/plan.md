# Plan: Support chat agent and logs

- Spec: specs/02-agent-logs/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Build Feature 2 in three modules:

- `copilot/logs.py` is the deterministic JSON Lines layer: `log_event` masks PII and secrets recursively, truncates text by event, appends one JSON object per line and returns the written dict; `summarize_logs` counts the exact eight L7 totals and returns zeros for a missing file.
- `copilot/agent.py` builds the five thin tools, instructions and `create_agent` graph. `build_agent` never creates a model; it uses the passed `model`, defaults the checkpointer to `InMemorySaver`, reads `thread_id` from the invocation config and wires middleware in this outermost-to-innermost order:
  1. `ChatLogMiddleware` — logs `message_in` and the final safe `message_out`.
  2. `InputGuardMiddleware` — checks/masks the customer message before any model call; blocks with the exact reply, logs `guardrail_blocked`, tracks 3 blocks per thread, creates one ticket and logs `chat_flagged`.
  3. `OutputGuardMiddleware` — checks each model reply after the model, replaces a leaking reply and logs `prompt_leak_blocked`, and masks PII before output.
  4. LangChain `HumanInTheLoopMiddleware` — staff approval before `issue_refund` runs, backed by the checkpointer; approval decisions are logged with decision and reason.
  5. Tool error handling and tool wrappers — every tool call is timed and logged; exceptions are logged and returned to the model so the chat continues.
- `copilot/cli.py` is the terminal front end: `chat` loops on input, treats only exact trimmed whole-line `new` and `exit` as commands, uses a new `thread_id` for each chat, displays tool names while working, prints the reply only after safety checks, handles the approval interrupt/resume, and exposes `logs` and `logs --last N`.
- `copilot/config.py` and `copilot/store.py` stay unchanged. Tests use `tests/fakes.py::FakeChatModel` and `tmp_path`; no test uses the network or a real model.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/logs.py` | New | `log_event`, `summarize_logs`, PII/secret scrubbing, truncation and summary helpers |
| `copilot/agent.py` | New | `TOOL_NAMES`, `build_tools`, `build_system_prompt`, `build_agent`, middleware classes, approval and tool-error helpers |
| `copilot/cli.py` | New | `run_chat`, `new_thread_id`, `show_logs`, `main`; terminal `chat` and `logs` commands |
| `tests/test_agent.py` | New | 29 tests, one for every R24–R29 criterion |
| `tests/test_logs.py` | New | 23 tests, one for every L1–L8 criterion |
| `copilot/safety.py` | Changed minimally | Add the contract `check_input` needed by L3-e; existing `mask_pii` is reused |
| `copilot/config.py` | Unchanged | Existing `get_model` and `store_today` are used by CLI startup for R29 |
| `copilot/store.py` | Unchanged | Passed into the tools |
| `tests/fakes.py`, `data/*` | Unchanged / read-only | Fake model and supplied data |

> Note: `copilot/safety.py` is the only change outside your five-file list. `check_input` is in the TECH-REQUIREMENTS section 4 contract and is required for the L3-e blocking criterion.

## 3. Data

Log lines written by `copilot/logs.py`:

```json
{"time": "2026-12-21T14:05:09", "level": "INFO", "event": "message_in", "thread_id": "3f2a", "text": "Where is my order QB-1001?", "chars": 26}
```

```json
{"time": "2026-12-21T14:05:09", "level": "INFO", "event": "tool_call", "thread_id": "3f2a", "tool": "get_order", "args": {"order_id": "QB-1001"}, "ok": true, "ms": 12}
```

```json
{"time": "2026-12-21T14:05:09", "level": "INFO", "event": "message_out", "thread_id": "3f2a", "text": "Order QB-1001 was delivered on 2026-12-20."}
```

```json
{"time": "2026-12-21T14:05:09", "level": "INFO", "event": "approval", "thread_id": "3f2a", "tool": "issue_refund", "decision": "approve", "reason": "Spoiled milk confirmed"}
```

Summary returned by `summarize_logs`:

```python
{
    "messages_in": 2,
    "messages_out": 2,
    "tool_calls": 3,
    "tool_errors": 1,
    "blocked": 2,
    "refunds_approved": 1,
    "refunds_rejected": 1,
    "errors": 2,
}
```

Per-chat state:

```python
thread_id: str                    # from invocation config; new uuid on start/new
messages: checkpointer state per thread_id
blocked_count: per-thread state   # reset by a new thread_id
tools: closures over one Store and one log_path
```

## 4. Functions

| Function / class | Input | Output | Rules |
|---|---|---|---|
| `TOOL_NAMES` | constant | `["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]` | R24 |
| `log_event(path, event, level="INFO", **fields)` | log path, event name, level, details | writes one JSON line and returns its dict; masks nested PII/secrets and truncates event text | L1–L6 |
| `summarize_logs(path)` | log path | dict with exactly the eight L7 counts; zeros if missing | L7 |
| `build_tools(store, log_path)` | store and log path | five LangChain tools with exact names, signatures and docstrings; timed/logged; errors caught | R24, R28, L3, L5 |
| `build_system_prompt(store)` | store | instruction text with store policies and R25 behaviours | R25 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | model, store, optional checkpointer and log path | compiled agent from `create_agent`; uses `InMemorySaver` when checkpointer is `None` | R24–R29, L1–L8 |
| `ChatLogMiddleware` | middleware class | logs `message_in` and safe `message_out` with `thread_id` | L1, L2, L3, L4 |
| `InputGuardMiddleware` | middleware class | blocks before model, logs `guardrail_blocked`/`message_out`, creates one ticket and logs `chat_flagged` at 3 blocks | R27, L3 |
| `OutputGuardMiddleware` | middleware class | replaces leaking model reply, logs `prompt_leak_blocked`, masks output PII | R27, L3, L4 |
| `build_approval_middleware(log_path)` / approval helper | log path and resumed decision | configures `HumanInTheLoopMiddleware` for `issue_refund`; logs `approval` with decision and reason | R24, L3, L6 |
| `recover_tool_error(...)` | tool name, error, thread id, log path | logs failed tool call and `error`, returns safe error result so the run continues | R28, L3, L5 |
| `run_chat(model, store, log_path=..., checkpointer=None, input_fn=input, output_fn=print)` | injectable terminal/model inputs | runs chat loop, handles `new`/`exit`, tool steps and approvals | R24, R26, R27, L3, L6 |
| `new_thread_id()` | none | unique chat ID | R26, R27 |
| `show_logs(path="logs/copilot.jsonl", last=None, output_fn=print)` | log path and optional line count | prints masked summary or last N log lines | L7, L8 |
| `main(argv=None)` | CLI arguments | runs `chat` / `logs [--last N]`; catches missing-setting errors clearly | R27, R29, L8 |

### Rule-to-function map

| Rule | Main functions / classes |
|---|---|
| R24 | `build_tools`, `TOOL_NAMES`, `build_agent`, approval middleware |
| R25 | `build_system_prompt`, `build_agent`, `build_tools` |
| R26 | `build_agent` with checkpointer, `new_thread_id`, `run_chat` |
| R27 | `run_chat`, `main`, `build_agent`, `ChatLogMiddleware`, `InputGuardMiddleware`, `OutputGuardMiddleware` |
| R28 | `build_tools` error wrappers, `recover_tool_error`, `build_agent`, `log_event` |
| R29 | `config.get_model`, `config.store_today`, `build_agent`, `main`, `log_event` |
| L1 | `log_event` |
| L2 | `log_event` |
| L3 | `ChatLogMiddleware`, `InputGuardMiddleware`, `OutputGuardMiddleware`, `build_tools`, approval helper, `recover_tool_error` |
| L4 | `log_event`, `mask_pii`, secret scrubbing and truncation helpers |
| L5 | `build_tools` logged wrapper, `recover_tool_error` |
| L6 | approval helper and `run_chat` decision handler |
| L7 | `summarize_logs` |
| L8 | `show_logs`, `main` |

## 5. Screens

Terminal only.

- `uv run python -m copilot.cli chat`:
  - prompts for a message;
  - prints tool progress such as `[tool] get_order` while working;
  - pauses before `issue_refund`, shows order ID, item, reason and amount, then asks approve/reject and a reason;
  - prints the final safe reply only after all output checks;
  - `new` starts a fresh chat with a new `thread_id`;
  - `exit` ends the chat and leaves logs in place.
- `uv run python -m copilot.cli logs`: prints all eight summary counts in readable form.
- `uv run python -m copilot.cli logs --last 20`: prints the last N masked log lines in order.
- Missing settings print a clear error naming the missing setting and stop before chat/model use.

## 6. Test plan

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R24a_get_order_returns_masked_qb1001` | R24-a | `tests/test_agent.py` |
| `test_R24b_get_order_unknown_is_not_found` | R24-b | `tests/test_agent.py` |
| `test_R24c_find_products_milk_case_insensitive` | R24-c | `tests/test_agent.py` |
| `test_R24d_check_refund_fresh_day_1_eligible` | R24-d | `tests/test_agent.py` |
| `test_R24e_check_refund_fresh_day_2_too_late` | R24-e | `tests/test_agent.py` |
| `test_R24f_check_refund_other_day_7_eligible` | R24-f | `tests/test_agent.py` |
| `test_R24g_check_refund_other_day_8_too_late` | R24-g | `tests/test_agent.py` |
| `test_R24h_check_refund_non_delivered_refused` | R24-h | `tests/test_agent.py` |
| `test_R24i_issue_refund_waits_for_staff_approval` | R24-i | `tests/test_agent.py` |
| `test_R24j_rejected_refund_is_not_recorded` | R24-j | `tests/test_agent.py` |
| `test_R24k_create_ticket_valid_and_invalid_order` | R24-k | `tests/test_agent.py` |
| `test_R24l_five_tools_have_clear_descriptions` | R24-l | `tests/test_agent.py` |
| `test_R25a_instructions_include_store_policies` | R25-a | `tests/test_agent.py` |
| `test_R25b_order_answer_uses_get_order_facts` | R25-b | `tests/test_agent.py` |
| `test_R25c_refund_checked_before_promise` | R25-c | `tests/test_agent.py` |
| `test_R25d_replies_in_roman_urdu` | R25-d | `tests/test_agent.py` |
| `test_R25e_replies_in_urdu` | R25-e | `tests/test_agent.py` |
| `test_R25f_unrelated_topic_is_refused` | R25-f | `tests/test_agent.py` |
| `test_R25g_cancellation_creates_ticket` | R25-g | `tests/test_agent.py` |
| `test_R26a_same_chat_remembers_qb1001` | R26-a | `tests/test_agent.py` |
| `test_R26b_different_chats_do_not_share_history` | R26-b | `tests/test_agent.py` |
| `test_R26c_new_chat_has_new_thread_id_and_no_history` | R26-c | `tests/test_agent.py` |
| `test_R27a_terminal_shows_tool_steps_then_safe_reply` | R27-a | `tests/test_agent.py` |
| `test_R27b_output_guard_hides_secret_before_printing` | R27-b | `tests/test_agent.py` |
| `test_R27c_new_command_is_not_sent_to_model` | R27-c | `tests/test_agent.py` |
| `test_R27d_exit_command_ends_chat_and_keeps_logs` | R27-d | `tests/test_agent.py` |
| `test_R28a_broken_get_order_apologises_and_chat_continues` | R28-a | `tests/test_agent.py` |
| `test_R29a_configured_model_and_date_hide_api_key` | R29-a | `tests/test_agent.py` |
| `test_R29b_missing_setting_stops_startup` | R29-b | `tests/test_agent.py` |
| `test_L1a_chat_events_are_single_json_lines` | L1-a | `tests/test_logs.py` |
| `test_L2a_every_log_line_has_required_fields` | L2-a | `tests/test_logs.py` |
| `test_L3a_message_in_logs_masked_text_and_chars` | L3-a | `tests/test_logs.py` |
| `test_L3b_message_out_logs_masked_reply` | L3-b | `tests/test_logs.py` |
| `test_L3c_tool_call_logs_name_masked_args_ok_ms` | L3-c | `tests/test_logs.py` |
| `test_L3d_approval_event_logs_approve_and_reason` | L3-d | `tests/test_logs.py` |
| `test_L3e_jailbreak_logs_blocked_event_and_reply` | L3-e | `tests/test_logs.py` |
| `test_L3f_prompt_leak_logs_blocked_and_safe_reply` | L3-f | `tests/test_logs.py` |
| `test_L3g_third_blocked_message_tickets_once` | L3-g | `tests/test_logs.py` |
| `test_L3h_tool_error_logs_error_and_chat_continues` | L3-h | `tests/test_logs.py` |
| `test_L4a_log_masks_pii_in_strings_dicts_lists` | L4-a | `tests/test_logs.py` |
| `test_L4b_log_truncates_message_and_blocked_text` | L4-b | `tests/test_logs.py` |
| `test_L4c_log_never_contains_api_key` | L4-c | `tests/test_logs.py` |
| `test_L5a_tool_call_logs_success_with_ms` | L5-a | `tests/test_logs.py` |
| `test_L5b_tool_call_logs_failure_with_ms` | L5-b | `tests/test_logs.py` |
| `test_L5c_ticket_tool_args_mask_phone` | L5-c | `tests/test_logs.py` |
| `test_L6a_approval_logs_approve_with_reason` | L6-a | `tests/test_logs.py` |
| `test_L6b_approval_logs_reject_with_reason` | L6-b | `tests/test_logs.py` |
| `test_L7a_summary_counts_all_events` | L7-a | `tests/test_logs.py` |
| `test_L7b_summary_counts_auto_as_refund_approved` | L7-b | `tests/test_logs.py` |
| `test_L7c_summary_missing_file_is_zeros` | L7-c | `tests/test_logs.py` |
| `test_L8a_logs_command_prints_masked_summary` | L8-a | `tests/test_logs.py` |
| `test_L8b_logs_command_prints_last_20_masked` | L8-b | `tests/test_logs.py` |

## 7. Risks

- **Feature 3 overlap:** R27-b and L3-e/f/g depend on input/output guard behaviour described in Feature 3. Feature 2 implements only the contract hooks and checks needed by its own criteria; full G1–G10 limits and remaining guardrail tests stay in Feature 3.
- **Streaming safety:** Never stream model text to the terminal. Stream only tool names/steps, then print the final stored message after output checks so a secret cannot leak before replacement.
- **Thread isolation:** Keep block counts and memory per `thread_id` via graph/checkpointer state or the invocation context; no module-level mutable state. `new` must create a fresh `thread_id`.
- **Approval resume:** `issue_refund` must never execute before the checkpointed approval resume, and a reject must not consume a refund number. Carry the staff reason through the resume payload into the `approval` log.
- **Timing tests:** Monkeypatch the clock used around tool calls so `ms` values like 12 and 7 are deterministic; never sleep.
- **Log sanitization:** Mask first, truncate per event rule (500/200), preserve original `chars` count, mask inside nested dicts/lists, and scrub the configured API key from values before serializing.
- **Exact CLI commands:** Only exact trimmed whole-line `new` and `exit` are commands. Messages such as "I need a new kettle" go to the copilot.
- **No network in tests:** Use `FakeChatModel` and `tmp_path`; R29 tests use only a dummy key and never invoke the real model.

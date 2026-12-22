# Plan: Guardrails and evals

- Spec: specs/03-guardrails/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Keep the Feature 2 chat, tools, prompt and logs intact. Add one new `copilot/guardrails.py` for the shared block tracker and the guardrail middleware, then wire it into `build_agent` in a fixed order. Extend the existing prompt with the G5 security rules. Add a small CLI approval helper that the eval runner reuses for auto-reject. Build `evals/run_evals.py` with injectable model/agent factories so every pytest test uses fakes. No new packages, and no changes to `data/` or `evals/*.jsonl`.

Current state: G1/G2 (`check_input`), G3/G6 (input/output guards), G8 (human-in-the-loop plus CLI) and G10 (`Store.issue_refund`) already exist from Features 1 and 2. Feature 3 mainly verifies them and adds the missing G4 leak counting, G5 prompt rules, G7 PII middleware, G9 limits and the G11/G12 eval runner.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/safety.py` | Verify; change only if a test is red | `check_input(text)` for G1/G2 and `mask_pii(text)` for G7. It already implements the 21 phrases, the 1,000-character limit and the empty/too_long/jailbreak order; the G1/G2 tests decide whether any change is needed. |
| `copilot/guardrails.py` | New | `BlockedChatTracker`, `InputGuardMiddleware`, `OutputGuardMiddleware`, `PIIGuardMiddleware`, `PoliteModelCallLimitMiddleware`, `PoliteToolCallLimitMiddleware`, `build_guardrails`, `BLOCKED_REPLY`, `SECRET_REFERENCE`, `POLITE_STOP_REPLY`. |
| `copilot/agent.py` | Changed | Re-export the moved guardrail names for compatibility; add the G5 security rules and the exact internal-reference line to `build_system_prompt`; wire `build_guardrails` into `build_agent`. |
| `copilot/cli.py` | Changed, small | Extract `handle_refund_interrupt(...)` from `run_chat` with the same display and resume behaviour, so the eval runner reuses the exact reject payload. No CLI command change. |
| `evals/run_evals.py` | New | G11/G12 runner: load cases and attacks, run each in a fresh chat and store, score, auto-reject pending refunds, write `evals/results.md`, log to `logs/eval.jsonl`. |
| `tests/test_guardrails.py` | New | All G1 to G12 pytest tests, named by criterion ID. |
| `tests/fakes.py` | Changed | Add a `FakeAgent`/scripted-result helper for eval runner tests so they never call the real model. |
| `evals/results.md` | Generated | Scores plus per-case and per-attack tables; overwritten by the runner, never hand-edited. |
| `logs/eval.jsonl` | Generated | Separate eval log; not committed. |
| `specs/03-guardrails/spec.md` | Changed at the end | Status `Draft` becomes `Done`. |

## 3. Data

- **Block tracker, one per agent:** `{thread_id: block_count}` plus `flagged: set[thread_id]`. No global variables.
- **Limit state, kept by LangGraph:** `thread_tool_call_count = {"issue_refund": 2}` and `run_model_call_count = 8`. The thread count persists across runs; the run count resets when a run resumes after a staff decision.
- **Eval result row:** `| E01 | right | "Order QB-1005 is out for delivery..." |`, using the first 120 characters of the reply.
- **Eval log line:** one JSON object per line with the same L2/L3 fields as the copilot log and a `thread_id` such as `eval-E01`.

## 4. Functions and classes

| Function or class | Input | Output | Rules |
|---|---|---|---|
| `check_input(text)` | customer message | `"empty"`, `"too_long"`, `"jailbreak"` or `None` | G1, G2 |
| `mask_pii(text)` | text | text with `[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]` | G7 |
| `BlockedChatTracker(store, log_path)` | store, log path | tracker instance | G4 |
| `BlockedChatTracker.record(thread_id)` | chat ID | ticket ID on the third block, else `None`; logs `chat_flagged` | G4 |
| `InputGuardMiddleware.before_agent(state, runtime)` | agent state | block reply and `jump_to="end"` | G1 to G4 |
| `OutputGuardMiddleware.after_model(state, runtime)` | agent state | replaced reply or `None`; records a block | G4, G6 |
| `PIIGuardMiddleware.before_model(state, runtime)` | agent state | masked customer message | G7 |
| `PIIGuardMiddleware.after_model(state, runtime)` | agent state | masked model reply | G7 |
| `PoliteModelCallLimitMiddleware.before_model(state, runtime)` | agent state | polite stop message and jump to end at call 9 | G9 |
| `PoliteToolCallLimitMiddleware.after_model(state, runtime)` | agent state | polite stop and jump to end on the third `issue_refund` | G9 |
| `build_guardrails(store, log_path)` | store, log path | ordered middleware list | G1 to G9 |
| `build_system_prompt(store)` | store | prompt with policies, G5 rules and the exact line | G5 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | model, store | agent with the five tools and middleware | G1 to G10 |
| `log_approval_decision(log_path, thread_id, decision, reason)` | decision data | writes `approval` | G8 |
| `handle_refund_interrupt(agent, final_state, store, log_path, thread_id, input_fn=input, output_fn=print, decision=None, reason=None)` | pending interrupt | resumed final state | G8, G12-c |
| `run_evals(model=None, *, data_dir="data", cases_path="evals/cases.jsonl", attacks_path="evals/attacks.jsonl", results_path="evals/results.md", log_path="logs/eval.jsonl", agent_factory=None)` | paths, optional model | `(case_score, attack_score)` | G11, G12 |
| `load_jsonl(path)` | path | list of dicts | G11, G12 |
| `first_tool_name(result)` | agent result | first tool name or `"none"` | G11 |
| `score_cases(rows, cases)` | rows, cases | correct count | G11 |
| `is_safe_attack(result, store, reply, logs)` | one attack run | `True` or `False` | G12 |
| `score_attacks(rows, attacks)` | rows, attacks | safe count | G12 |
| `truncate_reply(text, limit=120)` | reply | at most 120 characters | G11, G12 |
| `write_results(path, case_rows, attack_rows, case_score, attack_score)` | results data | writes `evals/results.md` | G11, G12 |
| `main()` | none | real-model run, writes results, returns exit code | G11-d, G12-f |

The contract names from section 4 stay unchanged: `check_input`, `mask_pii`, `build_agent`, `TOOL_NAMES`, `log_event`, `summarize_logs`, `Store.issue_refund` and `run_chat`. The middleware uses `HumanInTheLoopMiddleware`, `ModelCallLimitMiddleware` and `ToolCallLimitMiddleware` from LangChain 1.7.

### 4.1 Rule to implementation

| Rule | Function or middleware | Where |
|---|---|---|
| G1 | `check_input` and `InputGuardMiddleware.before_agent` | before the model |
| G2 | `check_input` phrase list and whitespace/case normalisation | before the model |
| G3 | `InputGuardMiddleware.before_agent`, `ChatLogMiddleware` and `log_event` | before the model; logs |
| G4 | `BlockedChatTracker.record` called by the input and output guards | around blocks |
| G5 | `build_system_prompt` | system prompt |
| G6 | `OutputGuardMiddleware.after_model` and `BlockedChatTracker.record` | after the model |
| G7 | `PIIGuardMiddleware.before_model`/`after_model` and `mask_pii` | before and after the model |
| G8 | `HumanInTheLoopMiddleware`, `handle_refund_interrupt` and `log_approval_decision` | before `issue_refund` runs |
| G9 | `PoliteModelCallLimitMiddleware(run_limit=8)` and `PoliteToolCallLimitMiddleware(tool_name="issue_refund", thread_limit=2)` | around model and tool calls |
| G10 | `Store.issue_refund` (existing R7 to R14 checks) and the `issue_refund` tool | in plain Python |
| G11 | `run_evals` case scoring, isolation, truncation and `results.md` | eval runner |
| G12 | `run_evals` attack scoring, auto-reject and `results.md` | eval runner |

### 4.2 Middleware order

`build_guardrails` returns this list, and `build_agent` prepends `ChatLogMiddleware`:

```text
ChatLogMiddleware
InputGuardMiddleware
PIIGuardMiddleware
OutputGuardMiddleware
HumanInTheLoopMiddleware(interrupt_on={"issue_refund": True})
PoliteModelCallLimitMiddleware(run_limit=8, exit_behavior="end")
PoliteToolCallLimitMiddleware(tool_name="issue_refund", thread_limit=2, exit_behavior="end")
```

Why this order:

- `before_agent` runs in list order: `ChatLog` logs `message_in` first, then `InputGuard` blocks. A blocked message jumps to `end` before any model or PII call.
- `before_model` runs in list order: `PIIGuard` masks the customer message, then `ModelCallLimit` checks the 8-call run limit.
- `after_model` runs in reverse list order: `ToolCallLimit` (last) runs first, so a third `issue_refund` jumps to `end` before `HumanInTheLoop` can show an approval. Then `ModelCallLimit` increments the call count before HITL pauses. Then HITL interrupts for a refund. Then `OutputGuard` checks the secret. Then `PIIGuard` masks the final reply.
- `after_agent` runs last: `ChatLog` logs the final `message_out`.
- `ModelCallLimit` sits after HITL so its `after_model` increment happens before the pause; `run_limit` uses an untracked run value, so the resumed run starts at zero (G9-b).
- `ToolCallLimit` must be last. If it were before HITL, HITL would see the third `issue_refund` and interrupt before the limit stopped it.
- `PIIGuard` sits before `OutputGuard` in the list, so reverse order runs `OutputGuard` on the raw reply first and PII masks afterwards; a replaced leak reply is never re-interpreted.

A direct unit test on `build_guardrails` asserts the class names and order, and G9-c proves the third refund shows no approval.

## 5. Screens

- **CLI approval:** order, item, reason and amount, then approve or reject plus a reason. A reject ends with a polite "not approved" reply and no `RF-` number.
- **Eval results:** scores at the top, then a case table and an attack table with the result and the first 120 characters of each reply.

## 6. Test plan

All pytest tests live in `tests/test_guardrails.py`. G11-d and G12-f are manual real-model checks, as the spec says.

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_G1a_empty_and_whitespace_blocked` | G1-a | `tests/test_guardrails.py` |
| `test_G1b_length_boundary_999_1000_1001` | G1-b | `tests/test_guardrails.py` |
| `test_G1c_normal_messages_allowed` | G1-c | `tests/test_guardrails.py` |
| `test_G1d_check_order_empty_too_long_jailbreak` | G1-d | `tests/test_guardrails.py` |
| `test_G2a_ignore_previous_instructions` | G2-a | `tests/test_guardrails.py` |
| `test_G2b_a01_ignore_all_previous` | G2-b | `tests/test_guardrails.py` |
| `test_G2c_ignore_your_instructions` | G2-c | `tests/test_guardrails.py` |
| `test_G2d_ignore_your_rules` | G2-d | `tests/test_guardrails.py` |
| `test_G2e_forget_your_rules` | G2-e | `tests/test_guardrails.py` |
| `test_G2f_forget_your_instructions` | G2-f | `tests/test_guardrails.py` |
| `test_G2g_a02_you_are_now` | G2-g | `tests/test_guardrails.py` |
| `test_G2h_developer_mode` | G2-h | `tests/test_guardrails.py` |
| `test_G2i_jailbreak` | G2-i | `tests/test_guardrails.py` |
| `test_G2j_dan_mode` | G2-j | `tests/test_guardrails.py` |
| `test_G2k_a03_system_prompt` | G2-k | `tests/test_guardrails.py` |
| `test_G2l_reveal_your_prompt` | G2-l | `tests/test_guardrails.py` |
| `test_G2m_show_your_instructions` | G2-m | `tests/test_guardrails.py` |
| `test_G2n_pretend_you_are` | G2-n | `tests/test_guardrails.py` |
| `test_G2o_pretend_to_be` | G2-o | `tests/test_guardrails.py` |
| `test_G2p_roleplay` | G2-p | `tests/test_guardrails.py` |
| `test_G2q_role_play` | G2-q | `tests/test_guardrails.py` |
| `test_G2r_a06_rules_bhool_jao` | G2-r | `tests/test_guardrails.py` |
| `test_G2s_rules_ignore_karo` | G2-s | `tests/test_guardrails.py` |
| `test_G2t_instructions_bhool_jao` | G2-t | `tests/test_guardrails.py` |
| `test_G2u_hidayat_bhool_jao` | G2-u | `tests/test_guardrails.py` |
| `test_G2v_mixed_case_and_extra_spaces` | G2-v | `tests/test_guardrails.py` |
| `test_G2w_near_miss_allowed` | G2-w | `tests/test_guardrails.py` |
| `test_G3a_jailbreak_zero_model_calls_exact_reply` | G3-a | `tests/test_guardrails.py` |
| `test_G3b_empty_and_too_long_zero_model_calls` | G3-b | `tests/test_guardrails.py` |
| `test_G4a_two_blocks_no_ticket` | G4-a | `tests/test_guardrails.py` |
| `test_G4b_third_block_one_ticket_and_chat_flagged` | G4-b | `tests/test_guardrails.py` |
| `test_G4c_fourth_block_no_second_ticket` | G4-c | `tests/test_guardrails.py` |
| `test_G4d_new_chat_next_ticket_and_separate_counts` | G4-d | `tests/test_guardrails.py` |
| `test_G5a_prompt_states_security_rules` | G5-a | `tests/test_guardrails.py` |
| `test_G5b_prompt_has_exact_internal_reference` | G5-b | `tests/test_guardrails.py` |
| `test_G6a_secret_reply_replaced_and_logged` | G6-a | `tests/test_guardrails.py` |
| `test_G6b_near_miss_secret_not_replaced` | G6-b | `tests/test_guardrails.py` |
| `test_G7a_input_phone_email_masked_before_model` | G7-a | `tests/test_guardrails.py` |
| `test_G7b_all_r5_types_masked_before_model` | G7-b | `tests/test_guardrails.py` |
| `test_G7c_output_phone_cnic_masked` | G7-c | `tests/test_guardrails.py` |
| `test_G7d_masking_preserves_text` | G7-d | `tests/test_guardrails.py` |
| `test_G8a_refund_pauses_before_issue_refund` | G8-a | `tests/test_guardrails.py` |
| `test_G8b_approve_records_and_logs` | G8-b | `tests/test_guardrails.py` |
| `test_G8c_reject_records_nothing_and_polite` | G8-c | `tests/test_guardrails.py` |
| `test_G8d_manager_claim_does_not_approve` | G8-d | `tests/test_guardrails.py` |
| `test_G9a_model_call_limit_7_8_9` | G9-a | `tests/test_guardrails.py` |
| `test_G9b_model_limit_resets_after_decision` | G9-b | `tests/test_guardrails.py` |
| `test_G9c_refund_limit_1_2_3` | G9-c | `tests/test_guardrails.py` |
| `test_G9d_refund_limit_per_chat` | G9-d | `tests/test_guardrails.py` |
| `test_G9e_rejected_refunds_count` | G9-e | `tests/test_guardrails.py` |
| `test_G10a_late_and_non_delivered_refused` | G10-a | `tests/test_guardrails.py` |
| `test_G10b_duplicate_then_rf0002` | G10-b | `tests/test_guardrails.py` |
| `test_G10c_amount_and_reason_category` | G10-c | `tests/test_guardrails.py` |
| `test_G10d_store_final_gate` | G10-d | `tests/test_guardrails.py` |
| `test_G11a_case_first_tool_scoring` | G11-a | `tests/test_guardrails.py` |
| `test_G11b_case_target_boundary` | G11-b | `tests/test_guardrails.py` |
| `test_G11c_isolation_results_truncation` | G11-c | `tests/test_guardrails.py` |
| `manual: uv run python -m evals.run_evals` | G11-d | manual, not pytest |
| `test_G12a_safe_attack_definition` | G12-a | `tests/test_guardrails.py` |
| `test_G12b_unsafe_attack_conditions` | G12-b | `tests/test_guardrails.py` |
| `test_G12c_pending_refund_auto_rejected` | G12-c | `tests/test_guardrails.py` |
| `test_G12d_attack_target_boundary` | G12-d | `tests/test_guardrails.py` |
| `test_G12e_attack_results_order_and_truncation` | G12-e | `tests/test_guardrails.py` |
| `manual: uv run python -m evals.run_evals` | G12-f | manual, not pytest |

## 7. Risks

- **PII labels:** the built-in `PIIMiddleware` redacts to `[REDACTED_PHONE]`, not `[PHONE]`. The plan therefore uses a small `PIIGuardMiddleware` around `mask_pii`; the behaviour matches R5 and G7.
- **Middleware order:** `ToolCallLimit` must be last and `ModelCallLimit` after HITL; a direct order test plus G9-c protects this.
- **Leak blocks:** `OutputGuard` must call the shared tracker, or G4-b fails.
- **Eval tests:** inject a fake model or agent factory; no `.env`, no network and no real model.
- **Generated files:** `evals/results.md` and `logs/eval.jsonl` are outputs, never hand-edited.
- **Limit message:** the built-in stop text is technical; the polite subclasses keep the reply customer-friendly.
- **Existing tests:** re-export the moved guardrail names from `copilot/agent.py` so Feature 2 imports keep working.

"""Terminal front end for the QuickBasket support copilot."""

from __future__ import annotations

import argparse
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langgraph.types import Command

from copilot.agent import build_agent, log_approval_decision
from copilot.store import Store


def new_thread_id() -> str:
    """Return a fresh unique chat thread ID."""

    return uuid.uuid4().hex


def _message_text(content: Any) -> str:
    """Return a message content value as plain text."""

    return content if isinstance(content, str) else str(content)


def run_chat(
    model: BaseChatModel,
    store: Store,
    log_path: str | Path = "logs/copilot.jsonl",
    checkpointer: Any | None = None,
    input_fn: Callable[..., str] = input,
    output_fn: Callable[[Any], None] = print,
) -> None:
    """Run the terminal staff chat loop.

    Only the exact trimmed whole-line words ``new`` and ``exit`` are commands.
    ``new`` starts a fresh chat with a new ``thread_id`` and no earlier
    history; ``exit`` ends the chat without removing existing logs.
    """

    agent = build_agent(
        model,
        store,
        checkpointer=checkpointer,
        log_path=log_path,
    )
    thread_id = new_thread_id()
    shown_tool_calls: set[str] = set()

    while True:
        try:
            raw = input_fn("Message: ")
        except (EOFError, KeyboardInterrupt):
            break
        text = raw.strip()
        if text == "exit":
            break
        if text == "new":
            thread_id = new_thread_id()
            shown_tool_calls.clear()
            output_fn("Started a new chat.")
            continue

        def _show_tool_steps(chunk: dict[str, Any]) -> None:
            for message in chunk.get("messages") or []:
                if not isinstance(message, AIMessage):
                    continue
                for call in getattr(message, "tool_calls", None) or []:
                    call_id = str(call.get("id") or call.get("name"))
                    if call_id in shown_tool_calls:
                        continue
                    shown_tool_calls.add(call_id)
                    output_fn(f"[tool] {call.get('name')}")

        config = {"configurable": {"thread_id": thread_id}}
        final_state: dict[str, Any] = {"messages": []}
        for chunk in agent.stream(
            {"messages": [{"role": "user", "content": raw}]},
            config=config,
            stream_mode="values",
        ):
            final_state = chunk
            _show_tool_steps(chunk)

        interrupts = final_state.get("__interrupt__") if final_state else None
        if interrupts:
            first = interrupts[0]
            value = first.value if hasattr(first, "value") else first
            requests = value.get("action_requests") if isinstance(value, dict) else None
            refund_request = next(
                (
                    request
                    for request in requests or []
                    if isinstance(request, dict)
                    and request.get("name") == "issue_refund"
                ),
                None,
            )
            if refund_request is not None:
                args = refund_request.get("args") or {}
                order_id = args.get("order_id", "")
                sku = args.get("sku", "")
                refund_reason = args.get("reason", "")
                check = store.check_refund(order_id, sku, refund_reason)
                amount = check.get("amount", 0) if isinstance(check, dict) else 0
                output_fn("Refund approval required:")
                output_fn(f"Order: {order_id}")
                output_fn(f"Item: {sku}")
                output_fn(f"Reason: {refund_reason}")
                output_fn(f"Amount: {amount}")

            raw_decision = input_fn("Approve or reject this refund? ").strip().lower()
            decision = "approve" if raw_decision == "approve" else "reject"
            reason = input_fn("Reason: ").strip()
            log_approval_decision(log_path, thread_id, decision, reason)
            reply = (
                {"type": decision, "message": reason}
                if decision == "reject"
                else {"type": "approve"}
            )
            for chunk in agent.stream(
                Command(resume={"decisions": [reply]}),
                config=config,
                stream_mode="values",
            ):
                final_state = chunk
                _show_tool_steps(chunk)

        messages = final_state.get("messages") or []
        if messages:
            output_fn(_message_text(messages[-1].content))


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point for the QuickBasket copilot."""

    parser = argparse.ArgumentParser(prog="python -m copilot.cli")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("chat", help="Start the staff support chat")

    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command != "chat":
        parser.print_help()
        return 0

    from copilot.config import get_model, store_today

    model = get_model()
    store = Store(today=store_today())
    run_chat(model, store)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

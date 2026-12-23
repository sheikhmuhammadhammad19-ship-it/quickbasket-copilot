"""Terminal front end for the QuickBasket support copilot."""

from __future__ import annotations

import argparse
import json
import os
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langgraph.types import Command

from copilot.agent import build_agent, log_approval_decision
from copilot.logs import summarize_logs
from copilot.safety import mask_pii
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


_SUMMARY_LABELS = (
    ("messages_in", "Messages in"),
    ("messages_out", "Messages out"),
    ("tool_calls", "Tool calls"),
    ("tool_errors", "Tool errors"),
    ("blocked", "Blocked"),
    ("refunds_approved", "Refunds approved"),
    ("refunds_rejected", "Refunds rejected"),
    ("errors", "Errors"),
)


def _format_log_record(record: dict[str, Any]) -> str:
    """Format one JSON log object as a readable, PII-masked line."""

    parts = [
        str(record.get("time", "")),
        str(record.get("level", "")),
        str(record.get("event", "")),
    ]
    if record.get("thread_id") is not None:
        parts.append(f"thread={record['thread_id']}")
    for key, value in record.items():
        if key in {"time", "level", "event", "thread_id"}:
            continue
        text = (
            value
            if isinstance(value, str)
            else json.dumps(value, ensure_ascii=False)
        )
        parts.append(f"{key}={text}")
    return mask_pii(" | ".join(parts))


def show_logs(
    path: str | Path = "logs/copilot.jsonl",
    last: int | None = None,
    output_fn: Callable[[Any], None] = print,
) -> None:
    """Print the masked log summary or the last ``last`` masked log lines."""

    log_path = Path(path)
    if last is None:
        summary = summarize_logs(log_path)
        for key, label in _SUMMARY_LABELS:
            output_fn(f"{label}: {summary.get(key, 0)}")
        return

    if not log_path.exists():
        return
    lines = [
        line
        for line in log_path.read_text("utf-8").splitlines()
        if line.strip()
    ]
    selected = lines[-last:] if last > 0 else []
    for raw_line in selected:
        try:
            record = json.loads(raw_line)
        except json.JSONDecodeError:
            output_fn(mask_pii(raw_line))
            continue
        if isinstance(record, dict):
            output_fn(_format_log_record(record))
        else:
            output_fn(mask_pii(raw_line))


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point for the QuickBasket copilot."""

    parser = argparse.ArgumentParser(prog="python -m copilot.cli")
    subparsers = parser.add_subparsers(dest="command")

    subparsers.add_parser("chat", help="Start the staff support chat")
    subparsers.add_parser(
        "rebuild-index",
        help="Rebuild the help center search index",
    )
    logs_parser = subparsers.add_parser("logs", help="Show the safe log summary")
    logs_parser.add_argument(
        "--last",
        type=int,
        default=None,
        metavar="N",
        help="Show only the last N masked log lines",
    )

    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.command == "logs":
        show_logs(last=args.last)
        return 0
    if args.command == "rebuild-index":
        from copilot import config
        from copilot.knowledge import build_index

        embeddings = config.get_embeddings()
        client = config.get_vector_client()
        try:
            collection = (
                os.getenv("QDRANT_COLLECTION", "quickbasket_help").strip()
                or "quickbasket_help"
            )
            counts = build_index(
                client,
                embeddings,
                collection=collection,
            )
            print(f"Pages: {counts['pages']}")
            print(f"Chunks: {counts['chunks']}")
        finally:
            client.close()
        return 0
    if args.command != "chat":
        parser.print_help()
        return 0

    from copilot.config import get_model, store_today

    try:
        model = get_model()
        store = Store(today=store_today())
    except RuntimeError as exc:
        print(f"Startup failed: {exc}")
        return 1
    run_chat(model, store)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

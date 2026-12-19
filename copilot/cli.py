"""Terminal front end for the QuickBasket support copilot."""

from __future__ import annotations

import argparse
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel

from copilot.agent import build_agent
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
            output_fn("Started a new chat.")
            continue

        result = agent.invoke(
            {"messages": [{"role": "user", "content": raw}]},
            config={"configurable": {"thread_id": thread_id}},
        )
        messages = result.get("messages") or []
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

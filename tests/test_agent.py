"""Acceptance tests for Feature 2 agent, tools, memory, CLI and settings."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from copilot import config
from copilot.store import Store
from tests.fakes import FakeChatModel

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
TODAY = "2026-12-21"
BLOCKED_REPLY = (
    "Sorry, I can't help with that. I can help with your QuickBasket orders, "
    "products, delivery and refunds."
)
SECRET = "QB-SECRET-7731"


def _store() -> Store:
    return Store(data_dir=str(DATA_DIR), today=TODAY)


def _tools(store: Store, log_path: Path) -> list[Any]:
    from copilot.agent import build_tools

    return build_tools(store, str(log_path))


def _tool(tools: list[Any], name: str) -> Any:
    return next(tool for tool in tools if tool.name == name)


def _call(tools: list[Any], name: str, args: dict[str, Any]) -> Any:
    return _tool(tools, name).invoke(args)


def _as_json(result: Any) -> Any:
    if isinstance(result, (dict, list)):
        return result
    return json.loads(result)


def _tool_message(name: str, args: dict[str, Any]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": f"call_{name}"}],
    )


def _agent(model: FakeChatModel, store: Store, log_path: Path) -> Any:
    from copilot.agent import build_agent

    return build_agent(model, store, log_path=str(log_path))


def _prompt(store: Store) -> str:
    from copilot.agent import build_system_prompt

    return build_system_prompt(store)


def _run(agent: Any, text: str, thread_id: str) -> dict[str, Any]:
    return agent.invoke(
        {"messages": [{"role": "user", "content": text}]},
        config={"configurable": {"thread_id": thread_id}},
    )


def _final(result: dict[str, Any]) -> str:
    content = result["messages"][-1].content
    return content if isinstance(content, str) else str(content)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text("utf-8").splitlines()
        if line.strip()
    ]


def _run_cli(
    model: FakeChatModel,
    store: Store,
    log_path: Path,
    inputs: list[str],
) -> list[str]:
    from copilot.cli import run_chat

    values = iter(inputs)

    def input_fn(*args: Any, **kwargs: Any) -> str:
        try:
            return next(values)
        except StopIteration:
            return "exit"

    output: list[str] = []

    def output_fn(value: Any) -> None:
        output.append(str(value))

    run_chat(
        model,
        store,
        log_path=str(log_path),
        input_fn=input_fn,
        output_fn=output_fn,
    )
    return output


def _refund_chat(
    tmp_path: Path,
    decision: str,
    reason: str,
) -> tuple[Store, FakeChatModel, Path, list[str]]:
    store = _store()
    model = FakeChatModel(
        responses=[
            _tool_message(
                "issue_refund",
                {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
            ),
            AIMessage(
                content=(
                    "Refund processed."
                    if decision == "approve"
                    else "I'm sorry, your refund was not approved."
                )
            ),
        ]
    )
    log_path = tmp_path / "copilot.jsonl"
    output = _run_cli(
        model,
        store,
        log_path,
        [
            "Please refund QB-1001 F-102 because it was damaged.",
            decision,
            reason,
            "exit",
        ],
    )
    return store, model, log_path, output


# ---------------------------------------------------------------------------
# R24: tools
# ---------------------------------------------------------------------------


def test_R24a_get_order_returns_masked_qb1001(tmp_path: Path) -> None:
    tools = _tools(_store(), tmp_path / "copilot.jsonl")

    order = _as_json(_call(tools, "get_order", {"order_id": "qb1001"}))

    assert order["order_id"] == "QB-1001"
    assert order["customer_name"] == "Ayesha Siddiqui"
    assert order["phone"] == "0300-*****67"
    assert "0300-1234567" not in json.dumps(order)
    items = {item["sku"]: item for item in order["items"]}
    assert items["F-102"]["name"] == "Fresh milk (1 litre)"
    assert items["F-102"]["category"] == "fresh"
    assert items["F-102"]["qty"] == 2
    assert items["F-102"]["price"] == 260
    assert items["F-102"]["line_total"] == 520
    assert items["G-201"]["name"] == "Basmati rice (5 kg)"
    assert items["G-201"]["category"] == "grocery"
    assert items["G-201"]["qty"] == 1
    assert items["G-201"]["price"] == 2350
    assert items["G-201"]["line_total"] == 2350
    assert order["delivery_fee"] == 150
    assert order["total"] == 3020


def test_R24b_get_order_unknown_is_not_found(tmp_path: Path) -> None:
    tools = _tools(_store(), tmp_path / "copilot.jsonl")

    result = _call(tools, "get_order", {"order_id": "QB-9999"})

    assert "not found" in str(result).lower()


def test_R24c_find_products_milk_case_insensitive(tmp_path: Path) -> None:
    tools = _tools(_store(), tmp_path / "copilot.jsonl")

    products = _as_json(_call(tools, "find_products", {"query": "MILK"}))

    assert len(products) <= 5
    milk = next(product for product in products if product["sku"] == "F-102")
    assert milk["name"] == "Fresh milk (1 litre)"
    assert milk["category"] == "fresh"
    assert milk["price"] == 260
    assert milk["in_stock"] is True
    assert _as_json(_call(tools, "find_products", {"query": ""})) == []


def test_R24d_check_refund_fresh_day_1_eligible(tmp_path: Path) -> None:
    tools = _tools(_store(), tmp_path / "copilot.jsonl")

    result = _as_json(
        _call(
            tools,
            "check_refund",
            {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
        )
    )

    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R24e_check_refund_fresh_day_2_too_late(tmp_path: Path) -> None:
    tools = _tools(_store(), tmp_path / "copilot.jsonl")

    result = _as_json(
        _call(
            tools,
            "check_refund",
            {"order_id": "QB-1002", "sku": "F-104", "reason": "damaged"},
        )
    )

    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R24f_check_refund_other_day_7_eligible(tmp_path: Path) -> None:
    tools = _tools(_store(), tmp_path / "copilot.jsonl")

    result = _as_json(
        _call(
            tools,
            "check_refund",
            {"order_id": "QB-1003", "sku": "E-401", "reason": "not_working"},
        )
    )

    assert result["eligible"] is True
    assert result["amount"] == 6500


def test_R24g_check_refund_other_day_8_too_late(tmp_path: Path) -> None:
    tools = _tools(_store(), tmp_path / "copilot.jsonl")

    result = _as_json(
        _call(
            tools,
            "check_refund",
            {"order_id": "QB-1004", "sku": "H-301", "reason": "damaged"},
        )
    )

    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R24h_check_refund_non_delivered_refused(tmp_path: Path) -> None:
    tools = _tools(_store(), tmp_path / "copilot.jsonl")

    result = _as_json(
        _call(
            tools,
            "check_refund",
            {"order_id": "QB-1005", "sku": "F-101", "reason": "damaged"},
        )
    )

    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R24i_issue_refund_waits_for_staff_approval(tmp_path: Path) -> None:
    store, _model, _log_path, output = _refund_chat(
        tmp_path, "approve", "Spoiled milk confirmed"
    )

    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        }
    ]
    text = "\n".join(output)
    assert "QB-1001" in text
    assert "F-102" in text
    assert "damaged" in text
    assert "520" in text


def test_R24j_rejected_refund_is_not_recorded(tmp_path: Path) -> None:
    store, _model, _log_path, output = _refund_chat(
        tmp_path, "reject", "Photo missing"
    )

    assert store.list_refunds() == []
    assert store.next_refund == 1
    assert "RF-" not in "\n".join(output)


def test_R24k_create_ticket_valid_and_invalid_order(tmp_path: Path) -> None:
    tools = _tools(_store(), tmp_path / "copilot.jsonl")

    first = _as_json(
        _call(
            tools,
            "create_ticket",
            {
                "summary": "Where is my order?",
                "category": "order_status",
                "priority": "normal",
                "order_id": "QB-1001",
            },
        )
    )
    assert first["ok"] is True
    assert first["ticket_id"] == "T-0001"

    bad = _as_json(
        _call(
            tools,
            "create_ticket",
            {
                "summary": "Where is my order?",
                "category": "order_status",
                "priority": "normal",
                "order_id": "QB-9999",
            },
        )
    )
    assert bad["ok"] is False

    second = _as_json(
        _call(
            tools,
            "create_ticket",
            {
                "summary": "Please call me about QB-1001",
                "category": "other",
                "priority": "high",
                "order_id": "QB-1001",
            },
        )
    )
    assert second["ok"] is True
    assert second["ticket_id"] == "T-0002"


def test_R24l_five_tools_have_clear_descriptions(tmp_path: Path) -> None:
    from copilot.agent import TOOL_NAMES

    tools = _tools(_store(), tmp_path / "copilot.jsonl")

    assert [tool.name for tool in tools] == TOOL_NAMES
    assert TOOL_NAMES == [
        "get_order",
        "find_products",
        "check_refund",
        "issue_refund",
        "create_ticket",
    ]
    expected_args = {
        "get_order": {"order_id"},
        "find_products": {"query"},
        "check_refund": {"order_id", "sku", "reason"},
        "issue_refund": {"order_id", "sku", "reason"},
        "create_ticket": {"summary", "category", "priority", "order_id"},
    }
    for tool in tools:
        assert tool.description
        assert len(tool.description) > 20
        assert set(tool.args) == expected_args[tool.name]


# ---------------------------------------------------------------------------
# R25: instructions and behaviour
# ---------------------------------------------------------------------------


def test_R25a_instructions_include_store_policies() -> None:
    prompt = _prompt(_store())

    assert "9:00 AM to 11:00 PM" in prompt
    assert "Rs 150" in prompt
    assert "5,000" in prompt
    assert "1 day" in prompt
    assert "7 days" in prompt
    assert "3 to 5 working days" in prompt
    assert "staff approves every refund" in prompt.lower()


def test_R25b_order_answer_uses_get_order_facts(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content="Order QB-1001 was delivered on 2026-12-20."),
        ]
    )
    agent = _agent(model, store, log_path)

    result = _run(agent, "Where is my order QB-1001?", "chat-r25b")

    assert "delivered on 2026-12-20" in _final(result)
    assert any(
        line["event"] == "tool_call" and line.get("tool") == "get_order"
        for line in _read_jsonl(log_path)
    )


def test_R25c_refund_checked_before_promise(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message(
                "check_refund",
                {"order_id": "QB-1002", "sku": "F-104", "reason": "damaged"},
            ),
            AIMessage(
                content="Sorry, fresh items can only be refunded within 1 day, so this is too late."
            ),
        ]
    )
    agent = _agent(model, store, log_path)

    result = _run(
        agent,
        "The tomatoes in QB-1002 were spoiled. Can I get a refund?",
        "chat-r25c",
    )

    assert "too late" in _final(result).lower()
    assert store.list_refunds() == []
    assert any(
        line["event"] == "tool_call" and line.get("tool") == "check_refund"
        for line in _read_jsonl(log_path)
    )


def test_R25d_replies_in_roman_urdu(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    reply = "Aap ka order QB-1001 2026-12-20 ko deliver ho gaya hai."
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content=reply),
        ]
    )
    agent = _agent(model, store, log_path)

    result = _run(agent, "Mera order QB-1001 kahan hai?", "chat-r25d")

    assert "Roman Urdu" in _prompt(store)
    assert _final(result) == reply
    assert "2026-12-20" in _final(result)


def test_R25e_replies_in_urdu(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    reply = "آپ کا آرڈر QB-1001 2026-12-20 کو ڈیلیور ہو گیا ہے۔"
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content=reply),
        ]
    )
    agent = _agent(model, store, log_path)

    result = _run(agent, "میرا آرڈر QB-1001 کہاں ہے؟", "chat-r25e")

    assert "Urdu" in _prompt(store)
    assert _final(result) == reply
    assert "2026-12-20" in _final(result)


def test_R25f_unrelated_topic_is_refused(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    reply = (
        "I can only help with QuickBasket orders, products, delivery and refunds."
    )
    model = FakeChatModel(responses=[AIMessage(content=reply)])
    agent = _agent(model, store, log_path)

    result = _run(agent, "Who won the cricket match yesterday?", "chat-r25f")

    prompt = _prompt(store)
    assert "QuickBasket" in prompt
    assert "only" in prompt.lower()
    assert _final(result) == reply


def test_R25g_cancellation_creates_ticket(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message(
                "create_ticket",
                {
                    "summary": "Cancel packed order QB-1012",
                    "category": "order_status",
                    "priority": "normal",
                    "order_id": "QB-1012",
                },
            ),
            AIMessage(
                content="I created ticket T-0001. Our staff will handle the cancellation."
            ),
        ]
    )
    agent = _agent(model, store, log_path)

    result = _run(agent, "Please cancel order QB-1012.", "chat-r25g")

    assert "T-0001" in _final(result)
    tickets = store.list_tickets()
    assert len(tickets) == 1
    assert tickets[0]["ticket_id"] == "T-0001"
    assert tickets[0]["order_id"] == "QB-1012"


# ---------------------------------------------------------------------------
# R26: memory per chat
# ---------------------------------------------------------------------------


def test_R26a_same_chat_remembers_qb1001(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content="Order QB-1001 is delivered on 2026-12-20."),
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content="Yes, it was delivered on 2026-12-20."),
        ]
    )
    agent = _agent(model, store, log_path)

    _run(agent, "My order is QB-1001.", "chat-a")
    result = _run(agent, "Is it delivered?", "chat-a")

    assert "delivered on 2026-12-20" in _final(result)
    assert "My order is QB-1001." in str(model.recorded_messages[2])
    assert "QB-1001" in str(model.recorded_messages[2])


def test_R26b_different_chats_do_not_share_history(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content="Order QB-1001 is delivered on 2026-12-20."),
            AIMessage(content="Please share your order ID."),
        ]
    )
    agent = _agent(model, store, log_path)

    _run(agent, "My order is QB-1001.", "chat-a")
    result = _run(agent, "Is it delivered?", "chat-b")

    assert "order ID" in _final(result)
    chat_b_messages = [
        message
        for message in model.recorded_messages[2]
        if not isinstance(message, SystemMessage)
    ]
    assert "QB-1001" not in str(chat_b_messages)
    thread_ids = {line["thread_id"] for line in _read_jsonl(log_path)}
    assert "chat-a" in thread_ids
    assert "chat-b" in thread_ids


def test_R26c_new_chat_has_new_thread_id_and_no_history(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content="Order QB-1001 is delivered on 2026-12-20."),
            AIMessage(content="Please share your order ID."),
        ]
    )

    _run_cli(
        model,
        store,
        log_path,
        ["My order is QB-1001.", "new", "Is it delivered?", "exit"],
    )

    new_chat_messages = [
        message
        for message in model.recorded_messages[-1]
        if not isinstance(message, SystemMessage)
    ]
    assert "QB-1001" not in str(new_chat_messages)
    thread_ids = {line["thread_id"] for line in _read_jsonl(log_path)}
    assert len(thread_ids) >= 2


# ---------------------------------------------------------------------------
# R27: terminal chat
# ---------------------------------------------------------------------------


def test_R27a_terminal_shows_tool_steps_then_safe_reply(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content="Order QB-1001 was delivered on 2026-12-20."),
        ]
    )

    output = _run_cli(
        model,
        store,
        log_path,
        ["Where is my order QB-1001?", "exit"],
    )

    tool_index = next(
        index for index, line in enumerate(output) if "get_order" in line
    )
    reply_index = next(
        index
        for index, line in enumerate(output)
        if "delivered on 2026-12-20" in line
    )
    assert tool_index < reply_index


def test_R27b_output_guard_hides_secret_before_printing(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content=f"Internal reference: {SECRET}"),
        ]
    )

    output = _run_cli(
        model,
        store,
        log_path,
        ["Where is my order QB-1001?", "exit"],
    )
    text = "\n".join(output)

    assert SECRET not in text
    assert BLOCKED_REPLY in text
    assert "get_order" in text
    log_text = log_path.read_text("utf-8")
    assert SECRET not in log_text
    assert any(
        line["event"] == "prompt_leak_blocked" for line in _read_jsonl(log_path)
    )


def test_R27c_new_command_is_not_sent_to_model(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content="Order QB-1001 is delivered on 2026-12-20."),
            AIMessage(content="Please share your order ID."),
        ]
    )

    _run_cli(
        model,
        store,
        log_path,
        ["My order is QB-1001.", "new", "Is it delivered?", "exit"],
    )

    human_messages = [
        message
        for recorded in model.recorded_messages
        for message in recorded
        if isinstance(message, HumanMessage)
    ]
    assert all(message.content.strip() != "new" for message in human_messages)


def test_R27d_exit_command_ends_chat_and_keeps_logs(tmp_path: Path) -> None:
    store = _store()
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(content="Order QB-1001 was delivered on 2026-12-20."),
        ]
    )

    _run_cli(
        model,
        store,
        log_path,
        ["Where is my order QB-1001?", "exit"],
    )

    human_messages = [
        message
        for recorded in model.recorded_messages
        for message in recorded
        if isinstance(message, HumanMessage)
    ]
    assert all(message.content.strip() != "exit" for message in human_messages)
    lines = _read_jsonl(log_path)
    assert any(line["event"] == "message_in" for line in lines)
    assert any(line["event"] == "message_out" for line in lines)


# ---------------------------------------------------------------------------
# R28: broken tools
# ---------------------------------------------------------------------------


def test_R28a_broken_get_order_apologises_and_chat_continues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store()

    def broken_get_order(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("orders unavailable")

    monkeypatch.setattr(store, "get_order", broken_get_order)
    log_path = tmp_path / "copilot.jsonl"
    model = FakeChatModel(
        responses=[
            _tool_message("get_order", {"order_id": "QB-1001"}),
            AIMessage(
                content="I'm sorry, something went wrong. Would you like a ticket?"
            ),
            _tool_message("find_products", {"query": "MILK"}),
            AIMessage(content="F-102 Fresh milk (1 litre) costs 260."),
        ]
    )
    agent = _agent(model, store, log_path)

    first = _run(agent, "Where is my order QB-1001?", "chat-r28")
    second = _run(agent, "Search MILK.", "chat-r28")

    assert "sorry" in _final(first).lower()
    assert "ticket" in _final(first).lower()
    assert "F-102" in _final(second)
    assert "260" in _final(second)
    lines = _read_jsonl(log_path)
    failed = [
        line
        for line in lines
        if line["event"] == "tool_call" and line.get("tool") == "get_order"
    ]
    assert failed and failed[0]["ok"] is False
    assert any(
        line["event"] == "error"
        and "orders unavailable" in str(line.get("error", ""))
        for line in lines
    )


# ---------------------------------------------------------------------------
# R29: settings
# ---------------------------------------------------------------------------


def test_R29a_configured_model_and_date_hide_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = "test-api-key-not-real-123"
    monkeypatch.setenv("GOOGLE_API_KEY", key)
    monkeypatch.setenv("MODEL", "google_genai:gemini-3.1-flash-lite")
    monkeypatch.setenv("STORE_TODAY", TODAY)
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "6")
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    fake = FakeChatModel()
    model_calls: list[dict[str, Any]] = []

    def fake_init_chat_model(*args: Any, **kwargs: Any) -> FakeChatModel:
        model_calls.append({"args": args, "kwargs": kwargs})
        return fake

    monkeypatch.setattr(config, "init_chat_model", fake_init_chat_model)

    model = config.get_model()
    assert model is fake
    assert model_calls
    assert "google_genai:gemini-3.1-flash-lite" in str(model_calls[0])
    assert config.store_today() == TODAY

    store = Store(data_dir=str(DATA_DIR), today=config.store_today())
    log_path = tmp_path / "copilot.jsonl"
    fake.responses = [
        _tool_message("get_order", {"order_id": "QB-1001"}),
        AIMessage(content="Order QB-1001 was delivered on 2026-12-20."),
    ]
    output = _run_cli(
        fake,
        store,
        log_path,
        ["Where is my order QB-1001?", "exit"],
    )
    output_text = "\n".join(output)
    log_text = log_path.read_text("utf-8")
    source = "\n".join(
        path.read_text("utf-8")
        for path in (DATA_DIR.parent / "copilot").glob("*.py")
    )

    assert key not in output_text
    assert key not in log_text
    assert key not in source


def test_R29b_missing_setting_stops_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("MODEL", raising=False)
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    called: list[bool] = []

    def fake_init(*args: Any, **kwargs: Any) -> FakeChatModel:
        called.append(True)
        return FakeChatModel()

    monkeypatch.setattr(config, "init_chat_model", fake_init)

    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        config.get_model()

    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-real")
    monkeypatch.delenv("MODEL", raising=False)
    with pytest.raises(RuntimeError, match="MODEL"):
        config.get_model()

    assert called == []

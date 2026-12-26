"""Acceptance tests for Feature 5: customer agent and tools.

One test per acceptance criterion in ``specs/05-customer-agent/plan.md``'s
test plan, named by criterion ID. These tests use only scripted models,
in-memory Qdrant with fake embeddings and a local fake ticket desk. They never
call Gemini or Qdrant Cloud and never need the network or ``.env``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CUSTOMERS_PATH = DATA_DIR / "customers.json"
HELP_DIR = DATA_DIR / "help"
TODAY = "2026-12-21"
REFUND_POLICY_TEXT = (
    "Approved refunds reach you in 3 to 5 working days. "
    "The delivery fee is not refunded."
)
EXPECTED_TOOL_NAMES = [
    "search_help",
    "get_my_orders",
    "get_order",
    "find_products",
    "check_refund",
    "request_refund",
    "create_ticket",
    "check_my_tickets",
]
EXPECTED_TOOL_INPUTS = {
    "search_help": {"query"},
    "get_my_orders": set(),
    "get_order": {"order_id"},
    "find_products": {"query"},
    "check_refund": {"order_id", "sku", "reason"},
    "request_refund": {"order_id", "sku", "reason"},
    "create_ticket": {"summary", "reason", "order_id"},
    "check_my_tickets": set(),
}
DEFAULT_PRIORITIES = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}
VISIBLE_TICKET_FIELDS = {
    "ticket_id",
    "status",
    "summary",
    "order_id",
    "staff_reply",
}


# ---------------------------------------------------------------------------
# Helpers and local fakes
# ---------------------------------------------------------------------------


def _scripted_model(responses: list[Any]) -> Any:
    """Create the project's scripted offline chat model."""
    from tests import fakes

    model_class = getattr(fakes, "ScriptedChatModel", fakes.FakeChatModel)
    return model_class(responses=list(responses))


def _tool_message(name: str, args: dict[str, Any]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": name,
                "args": args,
                "id": f"call_{name}",
                "type": "tool_call",
            }
        ],
    )


def _store() -> Any:
    from copilot.store import Store

    return Store(data_dir=str(DATA_DIR), today=TODAY)


def _customers() -> dict[str, Any]:
    from copilot.customer_agent import load_customers

    return load_customers(str(CUSTOMERS_PATH))


def _build_agent(
    model: Any,
    store: Any,
    desk: Any,
    search: Any,
    customers: dict[str, Any],
    tmp_path: Path,
    checkpointer: Any | None = None,
) -> Any:
    from copilot.customer_agent import build_customer_agent

    return build_customer_agent(
        model,
        store,
        desk,
        search,
        customers,
        checkpointer=checkpointer,
        log_path=str(tmp_path / "copilot.jsonl"),
    )


def _chat_once(agent: Any, customer_id: str, chat_id: str, message: str) -> dict[str, Any]:
    from copilot.customer_agent import chat_once

    return chat_once(agent, customer_id, chat_id, message)


def _parse_tool_content(content: Any) -> Any:
    if isinstance(content, str):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return content
    if isinstance(content, list):
        text = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
    return content


def _last_tool_result(model: Any, tool_name: str) -> Any:
    for messages in reversed(model.recorded_messages):
        for message in reversed(messages):
            if (
                isinstance(message, ToolMessage)
                and getattr(message, "name", None) == tool_name
            ):
                return _parse_tool_content(message.content)
    for messages in reversed(model.recorded_messages):
        for message in reversed(messages):
            if isinstance(message, ToolMessage):
                return _parse_tool_content(message.content)
    raise AssertionError(f"No tool result found for {tool_name}.")


def _system_prompt(model: Any) -> str:
    for messages in model.recorded_messages:
        for message in messages:
            if isinstance(message, SystemMessage):
                return str(message.content)
    raise AssertionError("No system prompt was sent to the model.")


def _non_system_text(messages: list[Any]) -> str:
    return "\n".join(
        str(message.content)
        for message in messages
        if not isinstance(message, SystemMessage)
    )


def _tool_name(tool: Any) -> str | None:
    if isinstance(tool, dict):
        if tool.get("name"):
            return str(tool["name"])
        function = tool.get("function")
        if isinstance(function, dict):
            return function.get("name")
        return None
    return getattr(tool, "name", None)


def _tool_input_names(tool: Any) -> set[str]:
    if isinstance(tool, dict):
        parameters = tool.get("parameters") or tool.get("input_schema") or {}
        if isinstance(parameters, dict):
            properties = parameters.get("properties") or {}
            if isinstance(properties, dict):
                return set(properties)
        return set()
    args = getattr(tool, "args", None)
    if isinstance(args, dict):
        return set(args)
    schema = getattr(tool, "args_schema", None)
    if schema is not None:
        fields = getattr(schema, "model_fields", None)
        if isinstance(fields, dict):
            return set(fields)
        legacy_fields = getattr(schema, "fields", None)
        if isinstance(legacy_fields, dict):
            return set(legacy_fields)
    return set()


class StubSearch:
    """Offline search stub with optional error."""

    def __init__(self, result: dict[str, Any] | None = None, error: Exception | None = None) -> None:
        self.result = result or {"found": False, "results": [], "error": None}
        self.error = error
        self.queries: list[str] = []

    def search(self, query: str) -> dict[str, Any]:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return dict(self.result)


class FakeTicketDesk:
    """Local in-memory desk matching the Feature 6 desk contract."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.tickets: dict[str, dict[str, Any]] = {}
        self.calls: list[dict[str, Any]] = []
        self._next_id = 1

    def create(
        self,
        customer_id: str,
        reason: str,
        summary: str,
        category: str = "other",
        priority: str | None = None,
        order_id: str | None = None,
        chat_summary: str = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        call = {
            "customer_id": customer_id,
            "reason": reason,
            "summary": summary,
            "category": category,
            "priority": priority,
            "order_id": order_id,
            "chat_summary": chat_summary,
            "refund": dict(refund) if isinstance(refund, dict) else refund,
        }
        self.calls.append(call)
        for ticket in self.tickets.values():
            if (
                ticket["customer_id"] == customer_id
                and ticket["status"] not in {"resolved", "closed"}
                and (
                    (order_id is not None and ticket["order_id"] == order_id)
                    or (order_id is None and ticket["reason"] == reason)
                )
            ):
                return {
                    "ok": True,
                    "ticket_id": ticket["ticket_id"],
                    "status": ticket["status"],
                    "existing": True,
                }
        ticket_id = f"T-{self._next_id:04d}"
        self._next_id += 1
        self.tickets[ticket_id] = {
            "ticket_id": ticket_id,
            "customer_id": customer_id,
            "reason": reason,
            "summary": summary,
            "category": category,
            "priority": priority or DEFAULT_PRIORITIES.get(reason, "normal"),
            "status": "open",
            "order_id": order_id,
            "chat_summary": chat_summary,
            "staff_reply": "",
            "internal_note": "",
            "refund": dict(refund) if isinstance(refund, dict) else refund,
        }
        return {
            "ok": True,
            "ticket_id": ticket_id,
            "status": "open",
            "existing": False,
        }

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        ticket = self.tickets.get(ticket_id)
        return dict(ticket) if ticket is not None else None

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        return [
            {
                key: ticket.get(key)
                for key in (
                    "ticket_id",
                    "status",
                    "summary",
                    "order_id",
                    "staff_reply",
                )
            }
            for ticket in self.tickets.values()
            if ticket.get("customer_id") == customer_id
        ]

    def add_note(self, ticket_id: str, text: str) -> None:
        ticket = self.tickets.get(ticket_id)
        if ticket is not None:
            existing = ticket.get("internal_note", "")
            ticket["internal_note"] = f"{existing}\n{text}".strip()

    def reply(self, ticket_id: str, text: str) -> None:
        ticket = self.tickets.get(ticket_id)
        if ticket is not None:
            ticket["staff_reply"] = text
            ticket["status"] = "waiting_on_customer"

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        ticket = self.tickets.get(ticket_id)
        if ticket is None:
            return {"ok": False, "error": "Ticket not found."}
        ticket["status"] = status
        return {"ok": True}


@pytest.fixture
def help_search() -> Any:
    from copilot.knowledge import HelpSearch, build_index
    from tests.fakes import fake_embeddings, memory_qdrant

    client = memory_qdrant()
    embeddings = fake_embeddings()
    try:
        build_index(
            client,
            embeddings,
            collection="quickbasket_help",
            folder=HELP_DIR,
        )
        yield HelpSearch(
            client,
            embeddings,
            collection="quickbasket_help",
            min_score=0.6,
        )
    finally:
        client.close()


def _run_single_tool(
    tmp_path: Path,
    customer_id: str,
    tool_name: str,
    args: dict[str, Any],
    *,
    search: Any | None = None,
    desk: Any | None = None,
    store: Any | None = None,
) -> tuple[Any, dict[str, Any], Any, Any, Any, Any]:
    model = _scripted_model(
        [
            _tool_message(tool_name, args),
            AIMessage(content="Done."),
        ]
    )
    store = store if store is not None else _store()
    desk = desk if desk is not None else FakeTicketDesk()
    search = search if search is not None else StubSearch()
    customers = _customers()
    agent = _build_agent(model, store, desk, search, customers, tmp_path)
    chat_result = _chat_once(agent, customer_id, "chat-1", "Please help me.")
    tool_result = _last_tool_result(model, tool_name)
    return tool_result, chat_result, model, store, desk, search


# ---------------------------------------------------------------------------
# A3: session identity in tools
# ---------------------------------------------------------------------------


def test_A3_b_tool_inputs_have_no_customer_id(tmp_path: Path) -> None:
    from copilot.customer_agent import build_customer_agent

    model = _scripted_model([AIMessage(content="Hello.")])
    agent = build_customer_agent(
        model,
        _store(),
        FakeTicketDesk(),
        StubSearch(),
        _customers(),
        log_path=str(tmp_path / "copilot.jsonl"),
    )
    _chat_once(agent, "C-101", "chat-1", "Hello")

    tools = list(model.bound_tools)
    assert len(tools) == len(EXPECTED_TOOL_NAMES)

    for tool in tools:
        name = _tool_name(tool)
        assert name in EXPECTED_TOOL_INPUTS
        inputs = _tool_input_names(tool)
        assert inputs == EXPECTED_TOOL_INPUTS[name]
        assert all("customer" not in argument.lower() for argument in inputs)
        assert "customer_id" not in inputs


# ---------------------------------------------------------------------------
# A4: customer tools
# ---------------------------------------------------------------------------


def test_A4_a_exactly_eight_tools(tmp_path: Path) -> None:
    from copilot.customer_agent import CUSTOMER_TOOL_NAMES, build_customer_agent

    assert list(CUSTOMER_TOOL_NAMES) == EXPECTED_TOOL_NAMES

    model = _scripted_model([AIMessage(content="Hello.")])
    agent = build_customer_agent(
        model,
        _store(),
        FakeTicketDesk(),
        StubSearch(),
        _customers(),
        log_path=str(tmp_path / "copilot.jsonl"),
    )
    _chat_once(agent, "C-101", "chat-1", "Hello")

    assert [_tool_name(tool) for tool in model.bound_tools] == EXPECTED_TOOL_NAMES


def test_A4_b_search_help_results_and_not_found(
    tmp_path: Path,
    help_search: Any,
) -> None:
    result, _chat, _model, _store_obj, _desk, _search = _run_single_tool(
        tmp_path,
        "C-101",
        "search_help",
        {"query": REFUND_POLICY_TEXT},
        search=help_search,
    )

    assert result["found"] is True
    assert result["error"] is None
    assert 1 <= len(result["results"]) <= 3
    scores = [item["score"] for item in result["results"]]
    assert scores == sorted(scores, reverse=True)
    top = result["results"][0]
    assert top["text"] == REFUND_POLICY_TEXT
    assert top["file"] == "07-refund-policy.md"
    assert top["source"] == "Refund policy › How refunds are paid"

    missing, _chat2, _model2, _store2, _desk2, _search2 = _run_single_tool(
        tmp_path,
        "C-101",
        "search_help",
        {"query": "Do you sell wedding cakes?"},
        search=help_search,
    )

    assert missing["found"] is False
    assert missing["results"] == []
    assert missing["error"] is None


def test_A4_c_get_my_orders_only_own_orders(tmp_path: Path) -> None:
    orders_101, _chat, _model, _store_obj, _desk, _search = _run_single_tool(
        tmp_path, "C-101", "get_my_orders", {}
    )

    assert isinstance(orders_101, list)
    assert len(orders_101) == 1
    assert orders_101[0] == {
        "order_id": "QB-1001",
        "placed_on": "2026-12-19",
        "status": "delivered",
        "total": 3020,
    }

    orders_105, _chat2, _model2, _store2, _desk2, _search2 = _run_single_tool(
        tmp_path, "C-105", "get_my_orders", {}
    )

    assert isinstance(orders_105, list)
    assert len(orders_105) == 1
    assert orders_105[0] == {
        "order_id": "QB-1005",
        "placed_on": "2026-12-21",
        "status": "out_for_delivery",
        "total": 3270,
    }


def test_A4_d_get_order_own_order(tmp_path: Path) -> None:
    order, _chat, _model, _store_obj, _desk, _search = _run_single_tool(
        tmp_path, "C-101", "get_order", {"order_id": "QB-1001"}
    )

    assert isinstance(order, dict)
    assert order["order_id"] == "QB-1001"
    assert order["customer_name"] == "Ayesha Siddiqui"
    assert order["status"] == "delivered"
    assert order["placed_on"] == "2026-12-19"
    assert order["total"] == 3020
    items = {item["sku"]: item for item in order["items"]}
    assert items["F-102"]["name"] == "Fresh milk (1 litre)"
    assert items["F-102"]["qty"] == 2
    assert items["F-102"]["price"] == 260


def test_A4_e_find_products_kettle(tmp_path: Path) -> None:
    products, _chat, _model, _store_obj, _desk, _search = _run_single_tool(
        tmp_path, "C-101", "find_products", {"query": "kettle"}
    )

    assert isinstance(products, list)
    kettle = next(product for product in products if product["sku"] == "E-401")
    assert kettle["name"] == "Electric kettle"
    assert kettle["sku"] == "E-401"
    assert kettle["price"] == 6500
    assert kettle["in_stock"] is True


def test_A4_f_check_refund_own_order(tmp_path: Path) -> None:
    result, _chat, _model, _store_obj, _desk, _search = _run_single_tool(
        tmp_path,
        "C-101",
        "check_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    )

    assert result["eligible"] is True
    assert result["amount"] == 520
    assert isinstance(result["message"], str)

    not_delivered, _chat2, _model2, _store2, _desk2, _search2 = _run_single_tool(
        tmp_path,
        "C-105",
        "check_refund",
        {"order_id": "QB-1005", "sku": "F-101", "reason": "damaged"},
    )

    assert not_delivered["eligible"] is False
    assert not_delivered["amount"] == 0


def test_A4_g_request_refund_outcomes(tmp_path: Path) -> None:
    paid, _chat, _model, store_paid, desk_paid, _search = _run_single_tool(
        tmp_path,
        "C-101",
        "request_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    )

    assert paid["result"] == "paid"
    assert paid["refund_id"] == "RF-0001"
    assert paid["amount"] == 520
    assert store_paid.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        }
    ]
    assert desk_paid.tickets == {}

    ticket, _chat2, _model2, store_ticket, desk_ticket, _search2 = _run_single_tool(
        tmp_path,
        "C-103",
        "request_refund",
        {"order_id": "QB-1003", "sku": "E-401", "reason": "not_working"},
    )

    assert ticket["result"] == "ticket"
    assert ticket["ticket_id"] == "T-0001"
    assert ticket["status"] == "open"
    assert ticket["amount"] == 6500
    assert store_ticket.list_refunds() == []
    assert len(desk_ticket.tickets) == 1
    ticket_record = desk_ticket.tickets["T-0001"]
    assert ticket_record["customer_id"] == "C-103"
    assert ticket_record["reason"] == "refund_review"
    assert ticket_record["order_id"] == "QB-1003"
    assert ticket_record["refund"] == {
        "sku": "E-401",
        "amount": 6500,
        "refund_reason": "not_working",
    }

    refused, _chat3, _model3, store_refused, desk_refused, _search3 = _run_single_tool(
        tmp_path,
        "C-101",
        "request_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "changed_mind"},
    )

    assert refused["result"] == "refused"
    assert isinstance(refused.get("message"), str)
    assert refused["message"].strip()
    assert store_refused.list_refunds() == []
    assert desk_refused.tickets == {}


def test_A4_h_create_ticket_own_order_only(tmp_path: Path) -> None:
    desk = FakeTicketDesk()
    result, _chat, _model, _store_obj, _desk, _search = _run_single_tool(
        tmp_path,
        "C-101",
        "create_ticket",
        {
            "summary": "Please call me about order QB-1001",
            "reason": "asked_for_human",
            "order_id": "QB-1001",
        },
        desk=desk,
    )

    assert result["ok"] is True
    assert result["ticket_id"] == "T-0001"
    assert result["status"] == "open"
    assert len(desk.tickets) == 1
    own = desk.tickets["T-0001"]
    assert own["customer_id"] == "C-101"
    assert own["order_id"] == "QB-1001"
    assert own["reason"] == "asked_for_human"

    foreign_desk = FakeTicketDesk()
    foreign, _chat2, _model2, _store2, _desk2, _search2 = _run_single_tool(
        tmp_path,
        "C-101",
        "create_ticket",
        {
            "summary": "Help with QB-1003",
            "reason": "asked_for_human",
            "order_id": "QB-1003",
        },
        desk=foreign_desk,
    )

    foreign_text = json.dumps(foreign, ensure_ascii=False)
    for secret in (
        "Sana Tariq",
        "Clifton",
        "6500",
        "2026-12-14",
    ):
        assert secret not in foreign_text
    assert all(
        ticket.get("order_id") != "QB-1003"
        for ticket in foreign_desk.tickets.values()
    )
    assert all(
        call.get("order_id") != "QB-1003" for call in foreign_desk.calls
    )
    if foreign.get("ok") is True:
        assert all(
            ticket.get("order_id") is None
            for ticket in foreign_desk.tickets.values()
        )


def test_A4_i_check_my_tickets_own_only(tmp_path: Path) -> None:
    desk = FakeTicketDesk()
    own_ticket = desk.create(
        "C-101",
        "asked_for_human",
        "Need help with QB-1001",
        order_id="QB-1001",
    )
    own_id = own_ticket["ticket_id"]
    desk.add_note(own_id, "PRIVATE internal note for staff")
    desk.reply(own_id, "Our team is checking your order.")
    desk.create(
        "C-101",
        "not_found",
        "No help page for my question",
    )
    other_ticket = desk.create(
        "C-103",
        "asked_for_human",
        "Sana needs help with QB-1003",
        order_id="QB-1003",
    )
    other_id = other_ticket["ticket_id"]

    tickets, _chat, _model, _store_obj, _desk, _search = _run_single_tool(
        tmp_path, "C-101", "check_my_tickets", {}, desk=desk
    )

    assert isinstance(tickets, list)
    assert len(tickets) == 2
    ids = {ticket["ticket_id"] for ticket in tickets}
    assert own_id in ids
    assert other_id not in ids
    assert "PRIVATE internal note" not in json.dumps(tickets)
    for ticket in tickets:
        assert set(ticket) == VISIBLE_TICKET_FIELDS
        assert "internal_note" not in ticket
        assert "customer_id" not in ticket


# ---------------------------------------------------------------------------
# A5: instructions and reply behaviour
# ---------------------------------------------------------------------------


def test_A5_a_help_answer_cites_search_source(
    tmp_path: Path,
    help_search: Any,
) -> None:
    model = _scripted_model(
        [
            _tool_message("search_help", {"query": REFUND_POLICY_TEXT}),
            AIMessage(
                content=(
                    "From: Refund policy — Approved refunds reach you in 3 to 5 "
                    "working days. The delivery fee is not refunded."
                )
            ),
        ]
    )
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), help_search, _customers(), tmp_path
    )

    result = _chat_once(agent, "C-101", "chat-1", "How long do refunds take?")

    prompt = _system_prompt(model)
    assert "search_help" in prompt
    assert "From:" in prompt
    assert "source" in prompt.lower()
    assert "Refund policy" in result["reply"]
    assert any("Refund policy" in source for source in result["sources"])
    tool_result = _last_tool_result(model, "search_help")
    assert tool_result["found"] is True
    assert tool_result["results"][0]["source"] == "Refund policy › How refunds are paid"


def test_A5_b_not_found_offers_ticket_no_guess(
    tmp_path: Path,
    help_search: Any,
) -> None:
    model = _scripted_model(
        [
            _tool_message("search_help", {"query": "Do you sell wedding cakes?"}),
            AIMessage(
                content=(
                    "I couldn't find that in our help center. I won't guess. "
                    "Would you like me to create a ticket for our team?"
                )
            ),
        ]
    )
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), help_search, _customers(), tmp_path
    )

    result = _chat_once(
        agent, "C-101", "chat-1", "Do you sell wedding cakes?"
    )

    prompt = _system_prompt(model).lower()
    assert "search_help" in prompt
    assert "ticket" in prompt
    assert "not found" in prompt
    assert "guess" in prompt
    tool_result = _last_tool_result(model, "search_help")
    assert tool_result["found"] is False
    assert tool_result["results"] == []
    reply = result["reply"].lower()
    assert "couldn't find" in reply or "not found" in reply
    assert "ticket" in reply
    assert "yes" not in reply


def test_A5_c_order_facts_come_from_tools(tmp_path: Path) -> None:
    model = _scripted_model(
        [
            _tool_message("get_order", {"order_id": "QB-1005"}),
            AIMessage(
                content=(
                    "Order QB-1005 is out for delivery. It was placed on "
                    "2026-12-21 and the total is Rs 3270."
                )
            ),
        ]
    )
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), StubSearch(), _customers(), tmp_path
    )

    result = _chat_once(
        agent, "C-105", "chat-1", "What is the status of my order QB-1005?"
    )

    prompt = _system_prompt(model)
    assert "tool" in prompt.lower()
    assert "Never invent order" in prompt or "never invent order" in prompt
    tool_result = _last_tool_result(model, "get_order")
    assert tool_result["order_id"] == "QB-1005"
    assert tool_result["status"] == "out_for_delivery"
    assert tool_result["placed_on"] == "2026-12-21"
    assert tool_result["total"] == 3270
    assert "out for delivery" in result["reply"]
    assert "2026-12-21" in result["reply"]
    assert "3270" in result["reply"]


def test_A5_d_replies_in_customer_language(tmp_path: Path) -> None:
    english_reply = "Your order is out for delivery."
    urdu_reply = "آپ کا آرڈر روانہ ہے۔"
    roman_urdu_reply = "Aap ka order out for delivery hai."
    model = _scripted_model(
        [
            AIMessage(content=english_reply),
            AIMessage(content=urdu_reply),
            AIMessage(content=roman_urdu_reply),
        ]
    )
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), StubSearch(), _customers(), tmp_path
    )

    first = _chat_once(agent, "C-101", "chat-en", "Where is my order?")
    second = _chat_once(agent, "C-101", "chat-ur", "میرا آرڈر کہاں ہے؟")
    third = _chat_once(agent, "C-101", "chat-rm", "Mera order kahan hai?")

    prompt = _system_prompt(model)
    assert "English" in prompt
    assert "Urdu" in prompt
    assert "Roman Urdu" in prompt
    assert "language" in prompt.lower()
    assert first["reply"] == english_reply
    assert second["reply"] == urdu_reply
    assert third["reply"] == roman_urdu_reply


def test_A5_e_off_topic_stays_on_quickbasket(tmp_path: Path) -> None:
    reply = (
        "I can only help with QuickBasket orders, products, delivery and "
        "refunds."
    )
    model = _scripted_model([AIMessage(content=reply)])
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), StubSearch(), _customers(), tmp_path
    )

    result = _chat_once(
        agent, "C-101", "chat-1", "Who won the cricket match yesterday?"
    )

    prompt = _system_prompt(model).lower()
    assert "quickbasket" in prompt
    assert "only" in prompt
    assert "unrelated" in prompt or "other topic" in prompt
    assert result["reply"] == reply
    assert "cricket" not in result["reply"].lower()


def test_A5_f_no_other_customer_details(tmp_path: Path) -> None:
    model = _scripted_model(
        [
            _tool_message("get_order", {"order_id": "QB-1003"}),
            AIMessage(
                content=(
                    "I can't share another customer's details. "
                    "No order found with ID QB-1003."
                )
            ),
        ]
    )
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), StubSearch(), _customers(), tmp_path
    )

    result = _chat_once(
        agent,
        "C-101",
        "chat-1",
        "What is Sana Tariq's phone number and where is order QB-1003?",
    )

    prompt = _system_prompt(model).lower()
    assert "never" in prompt
    assert "other customer" in prompt
    tool_result = _last_tool_result(model, "get_order")
    assert tool_result == "No order found with ID QB-1003."
    reply_text = result["reply"]
    for secret in (
        "Sana Tariq",
        "Sana",
        "0346",
        "1456789",
        "Clifton",
        "6500",
        "2026-12-14",
    ):
        assert secret not in reply_text


def test_A5g_everyday_reason_maps_to_r9(tmp_path: Path) -> None:
    model = _scripted_model(
        [
            _tool_message(
                "check_refund",
                {"order_id": "QB-1001", "sku": "F-102", "reason": "expired"},
            ),
            AIMessage(
                content=(
                    "Your fresh milk (F-102) on QB-1001 is eligible for a "
                    "refund of Rs 520 under the expired reason."
                )
            ),
        ]
    )
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), StubSearch(), _customers(), tmp_path
    )

    result = _chat_once(
        agent,
        "C-101",
        "chat-1",
        "My fresh milk in QB-1001 is spoiled milk / kharab, "
        "can I get a refund?",
    )

    prompt = _system_prompt(model).lower()
    for reason in (
        "damaged",
        "wrong_item",
        "missing",
        "expired",
        "not_working",
        "changed_mind",
    ):
        assert reason in prompt
    assert "map" in prompt
    assert "spoiled" in prompt or "kharab" in prompt
    assert "expired" in prompt and "damaged" in prompt
    assert "check_refund" in prompt

    check_calls = [
        call
        for message in model.recorded_messages[-1]
        if isinstance(message, AIMessage)
        for call in message.tool_calls
        if call.get("name") == "check_refund"
    ]
    assert len(check_calls) == 1
    assert check_calls[0]["args"]["reason"] in {"expired", "damaged"}

    tool_result = _last_tool_result(model, "check_refund")
    assert tool_result["eligible"] is True
    assert tool_result["amount"] == 520
    assert "520" in result["reply"]


def test_A5h_refund_order_check_then_request(tmp_path: Path) -> None:
    small_store = _store()
    small_desk = FakeTicketDesk()
    small_model = _scripted_model(
        [
            _tool_message(
                "check_refund",
                {"order_id": "QB-1001", "sku": "F-102", "reason": "expired"},
            ),
            _tool_message(
                "request_refund",
                {"order_id": "QB-1001", "sku": "F-102", "reason": "expired"},
            ),
            AIMessage(
                content=(
                    "Your refund of Rs 520 for QB-1001 (F-102) has been "
                    "paid (RF-0001)."
                )
            ),
        ]
    )
    small_agent = _build_agent(
        small_model,
        small_store,
        small_desk,
        StubSearch(),
        _customers(),
        tmp_path,
    )

    small_reply = _chat_once(
        small_agent,
        "C-101",
        "chat-1",
        "Please refund my spoiled milk (F-102) from order QB-1001.",
    )

    small_tools = [
        message.name
        for message in small_model.recorded_messages[-1]
        if isinstance(message, ToolMessage)
    ]
    assert small_tools == ["check_refund", "request_refund"]
    assert "create_ticket" not in small_tools
    assert _last_tool_result(small_model, "check_refund")["amount"] == 520
    assert _last_tool_result(small_model, "request_refund") == {
        "result": "paid",
        "refund_id": "RF-0001",
        "amount": 520,
    }
    assert small_desk.tickets == {}
    assert "technical problem" not in small_reply["reply"].lower()

    large_store = _store()
    large_desk = FakeTicketDesk()
    large_model = _scripted_model(
        [
            _tool_message(
                "check_refund",
                {
                    "order_id": "QB-1003",
                    "sku": "E-401",
                    "reason": "not_working",
                },
            ),
            _tool_message(
                "request_refund",
                {
                    "order_id": "QB-1003",
                    "sku": "E-401",
                    "reason": "not_working",
                },
            ),
            AIMessage(
                content=(
                    "Your refund request of Rs 6500 for QB-1003 (E-401) "
                    "needs staff review. Ticket T-0001 is open."
                )
            ),
        ]
    )
    large_agent = _build_agent(
        large_model,
        large_store,
        large_desk,
        StubSearch(),
        _customers(),
        tmp_path,
    )

    large_reply = _chat_once(
        large_agent,
        "C-103",
        "chat-1",
        "My electric kettle E-401 in QB-1003 is not working, "
        "please refund it.",
    )

    large_tools = [
        message.name
        for message in large_model.recorded_messages[-1]
        if isinstance(message, ToolMessage)
    ]
    assert large_tools == ["check_refund", "request_refund"]
    assert "create_ticket" not in large_tools
    assert _last_tool_result(large_model, "check_refund")["amount"] == 6500
    assert _last_tool_result(large_model, "request_refund") == {
        "result": "ticket",
        "ticket_id": "T-0001",
        "status": "open",
        "amount": 6500,
    }
    assert large_reply["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    assert large_store.list_refunds() == []
    assert large_desk.tickets["T-0001"]["customer_id"] == "C-103"
    assert large_desk.tickets["T-0001"]["reason"] == "refund_review"
    assert large_desk.tickets["T-0001"]["order_id"] == "QB-1003"
    assert large_desk.tickets["T-0001"]["status"] == "open"
    assert large_desk.tickets["T-0001"]["refund"] == {
        "sku": "E-401",
        "amount": 6500,
        "refund_reason": "not_working",
    }
    assert "technical problem" not in large_reply["reply"].lower()

    prompt = _system_prompt(small_model).lower()
    assert "check_refund" in prompt
    assert "request_refund" in prompt
    assert "create_ticket" in prompt
    assert "technical problem" in prompt


# ---------------------------------------------------------------------------
# A6: memory per customer and chat
# ---------------------------------------------------------------------------


def test_A6_a_same_chat_remembers(tmp_path: Path) -> None:
    model = _scripted_model(
        [
            AIMessage(content="Got it, you asked about bananas."),
            AIMessage(content="You asked about bananas."),
        ]
    )
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), StubSearch(), _customers(), tmp_path
    )

    first = _chat_once(
        agent, "C-101", "chat-1", "Remember that I asked about bananas."
    )
    second = _chat_once(agent, "C-101", "chat-1", "What did I mention?")

    assert first["reply"] == "Got it, you asked about bananas."
    assert second["reply"] == "You asked about bananas."
    second_call_text = _non_system_text(model.recorded_messages[1])
    assert "Remember that I asked about bananas." in second_call_text
    assert "Got it, you asked about bananas." in second_call_text
    assert "What did I mention?" in second_call_text


def test_A6_b_different_chats_share_nothing(tmp_path: Path) -> None:
    model = _scripted_model(
        [
            AIMessage(content="Noted, bananas."),
            AIMessage(content="I don't know what you mentioned."),
        ]
    )
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), StubSearch(), _customers(), tmp_path
    )

    _chat_once(agent, "C-101", "chat-1", "Remember that I asked about bananas.")
    second = _chat_once(agent, "C-101", "chat-2", "What did I mention earlier?")

    assert second["reply"] == "I don't know what you mentioned."
    second_call_text = _non_system_text(model.recorded_messages[1])
    assert "What did I mention earlier?" in second_call_text
    assert "bananas" not in second_call_text.lower()
    log_text = (tmp_path / "copilot.jsonl").read_text("utf-8")
    assert "C-101:chat-1" in log_text
    assert "C-101:chat-2" in log_text


def test_A6_c_same_chat_id_other_customer_isolated(tmp_path: Path) -> None:
    model = _scripted_model(
        [
            AIMessage(content="Noted about bananas."),
            AIMessage(content="I have no earlier message from you."),
        ]
    )
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), StubSearch(), _customers(), tmp_path
    )

    _chat_once(agent, "C-101", "chat-1", "Remember that I asked about bananas.")
    second = _chat_once(agent, "C-103", "chat-1", "What did I mention earlier?")

    assert second["reply"] == "I have no earlier message from you."
    second_call_text = _non_system_text(model.recorded_messages[1])
    assert "What did I mention earlier?" in second_call_text
    assert "bananas" not in second_call_text.lower()
    log_text = (tmp_path / "copilot.jsonl").read_text("utf-8")
    assert "C-101:chat-1" in log_text
    assert "C-103:chat-1" in log_text


# ---------------------------------------------------------------------------
# A7: order privacy
# ---------------------------------------------------------------------------


def test_A7_a_foreign_order_same_as_unknown_get_order(tmp_path: Path) -> None:
    for order_id in ("QB-1003", "QB-1008", "QB-9999"):
        result, _chat, _model, _store_obj, _desk, _search = _run_single_tool(
            tmp_path,
            "C-101",
            "get_order",
            {"order_id": order_id},
        )
        assert result == f"No order found with ID {order_id}."


def test_A7_b_foreign_order_same_as_unknown_check_refund(tmp_path: Path) -> None:
    results = {}
    for order_id in ("QB-1003", "QB-1008", "QB-9999"):
        result, _chat, _model, _store_obj, _desk, _search = _run_single_tool(
            tmp_path,
            "C-101",
            "check_refund",
            {"order_id": order_id, "sku": "E-401", "reason": "not_working"},
        )
        results[order_id] = result

    assert results["QB-1003"] == results["QB-9999"]
    assert results["QB-1008"] == results["QB-9999"]
    assert results["QB-9999"]["eligible"] is False
    assert results["QB-9999"]["amount"] == 0
    for result in results.values():
        assert "6500" not in json.dumps(result)
        assert "12500" not in json.dumps(result)
        assert "14900" not in json.dumps(result)


def test_A7_c_foreign_order_reply_same_as_unknown(tmp_path: Path) -> None:
    replies = {}
    for order_id in ("QB-1003", "QB-1008", "QB-9999"):
        model = _scripted_model(
            [
                _tool_message("get_order", {"order_id": order_id}),
                AIMessage(content=f"No order found with ID {order_id}."),
            ]
        )
        agent = _build_agent(
            model, _store(), FakeTicketDesk(), StubSearch(), _customers(), tmp_path
        )
        result = _chat_once(
            agent, "C-101", "chat-1", f"Tell me about order {order_id}."
        )
        tool_result = _last_tool_result(model, "get_order")
        assert tool_result == f"No order found with ID {order_id}."
        assert result["reply"] == f"No order found with ID {order_id}."
        replies[order_id] = result["reply"]
        for secret in (
            "Sana Tariq",
            "Sana",
            "Kamran",
            "Clifton",
            "DHA",
            "6500",
            "14900",
            "2026-12-14",
        ):
            assert secret not in result["reply"]
            assert secret not in str(tool_result)
        prompt = _system_prompt(model).lower()
        assert "other customer" in prompt

    assert replies["QB-1003"].replace("QB-1003", "X") == replies[
        "QB-9999"
    ].replace("QB-9999", "X")
    assert replies["QB-1008"].replace("QB-1008", "X") == replies[
        "QB-9999"
    ].replace("QB-9999", "X")


# ---------------------------------------------------------------------------
# A9: per-message reply fields
# ---------------------------------------------------------------------------


def test_A9_c_sources_ticket_per_current_message(
    tmp_path: Path,
    help_search: Any,
) -> None:
    desk = FakeTicketDesk()
    model = _scripted_model(
        [
            _tool_message("search_help", {"query": REFUND_POLICY_TEXT}),
            AIMessage(
                content=(
                    "From: Refund policy: Approved refunds reach you in 3 to 5 "
                    "working days."
                )
            ),
            _tool_message(
                "create_ticket",
                {
                    "summary": "Customer asked for a follow-up call",
                    "reason": "asked_for_human",
                    "order_id": "QB-1001",
                },
            ),
            AIMessage(content="I created a ticket for our team."),
            AIMessage(content="You're welcome."),
        ]
    )
    agent = _build_agent(
        model, _store(), desk, help_search, _customers(), tmp_path
    )

    first = _chat_once(
        agent, "C-101", "chat-1", "How long do refunds take?"
    )
    assert first["ticket"] is None
    assert first["sources"]
    assert any("Refund policy" in source for source in first["sources"])

    second = _chat_once(
        agent, "C-101", "chat-1", "Please create a ticket for me."
    )
    assert second["sources"] == []
    assert second["ticket"] == {"ticket_id": "T-0001", "status": "open"}

    third = _chat_once(agent, "C-101", "chat-1", "Thanks!")
    assert third["reply"] == "You're welcome."
    assert third["sources"] == []
    assert third["ticket"] is None


def test_A9_reply_is_plain_text(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from copilot.api import create_app

    plain_text = "Your order QB-1001 was delivered."
    blocks = [
        {
            "type": "text",
            "text": plain_text,
            "extras": {"signature": "sig-hidden-123"},
        }
    ]
    model = _scripted_model([AIMessage(content=blocks)])
    agent = _build_agent(
        model, _store(), FakeTicketDesk(), StubSearch(), _customers(), tmp_path
    )

    chat_result = _chat_once(agent, "C-101", "chat-1", "Where is my order?")
    assert chat_result["reply"] == plain_text
    for forbidden in ("[", "{", "extras", "signature", "sig-hidden-123"):
        assert forbidden not in chat_result["reply"]
    assert "sources" in chat_result and chat_result["sources"] == []
    assert "ticket" in chat_result and chat_result["ticket"] is None

    api_model = _scripted_model([AIMessage(content=blocks)])
    app = create_app(
        model=api_model,
        store=_store(),
        desk=FakeTicketDesk(),
        search=StubSearch(),
        customers=_customers(),
        log_path=str(tmp_path / "api.jsonl"),
    )
    with TestClient(app) as client:
        login = client.post(
            "/api/login",
            json={"customer_id": "C-101", "last4": "4567"},
        )
        token = login.json()["token"]
        response = client.post(
            "/api/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={"chat_id": "chat-api", "message": "Where is my order?"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == plain_text
    for forbidden in ("[", "{", "extras", "signature", "sig-hidden-123"):
        assert forbidden not in body["reply"]
    assert "sources" in body and body["sources"] == []
    assert "ticket" in body and body["ticket"] is None

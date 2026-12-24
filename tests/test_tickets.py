"""Acceptance tests for Feature 6: tickets, handover and staff desk.

One test per acceptance criterion in ``specs/06-tickets/plan.md``'s test plan,
named by criterion ID. These tests use only in-memory fakes, scripted models,
temporary SQLite paths and temporary logs. They never call Gemini, Qdrant Cloud,
the network or ``.env``.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
TODAY = "2026-12-21"
TOMORROW = "2026-12-22"
VISIBLE_TICKET_FIELDS = {
    "ticket_id",
    "status",
    "summary",
    "order_id",
    "staff_reply",
}
EXPECTED_CUSTOMER_TOOLS = [
    "search_help",
    "get_my_orders",
    "get_order",
    "find_products",
    "check_refund",
    "request_refund",
    "create_ticket",
    "check_my_tickets",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _store(
    today: str = TODAY,
    db_path: Path | str | None = None,
    data_dir: Path | str = DATA_DIR,
) -> Any:
    from copilot.store import Store

    if db_path is not None:
        return Store(
            data_dir=str(data_dir),
            today=today,
            db_path=str(db_path),
        )
    return Store(data_dir=str(data_dir), today=today)


def _desk(db_path: Path | str = ":memory:") -> Any:
    from copilot.tickets import TicketDesk

    return TicketDesk(db_path=str(db_path))


def _customers() -> dict[str, Any]:
    from copilot.customer_agent import load_customers

    return load_customers(str(DATA_DIR / "customers.json"))


def _model(
    responses: list[Any] | None = None,
    structured: list[Any] | None = None,
) -> Any:
    from tests import fakes

    model_class = getattr(fakes, "ScriptedChatModel", fakes.FakeChatModel)
    return model_class(
        responses=list(responses or []),
        structured_responses=list(structured or []),
    )


def _triage(
    *,
    category: str = "other",
    priority: str = "normal",
    language: str = "english",
    order_id: str | None = None,
    summary: str = "Customer needs help",
    needs_human: bool = True,
) -> Any:
    from copilot.triage import TicketTriage

    return TicketTriage(
        category=category,
        priority=priority,
        language=language,
        order_id=order_id,
        summary=summary,
        needs_human=needs_human,
    )


class StubSearch:
    """Offline help search stub with no network access."""

    def __init__(self, result: dict[str, Any] | None = None) -> None:
        self.result = result or {"found": False, "results": [], "error": None}

    def search(self, query: str) -> dict[str, Any]:
        return dict(self.result)


def _tool_message(
    name: str,
    args: dict[str, Any],
    call_id: str | None = None,
) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": name,
                "args": args,
                "id": call_id or f"call_{name}",
                "type": "tool_call",
            }
        ],
    )


def _build_agent(
    model: Any,
    store: Any,
    desk: Any,
    tmp_path: Path,
    *,
    search: Any | None = None,
    customers: dict[str, Any] | None = None,
) -> Any:
    from copilot.customer_agent import build_customer_agent

    return build_customer_agent(
        model,
        store,
        desk,
        search if search is not None else StubSearch(),
        customers if customers is not None else _customers(),
        log_path=str(tmp_path / "copilot.jsonl"),
    )


def _chat_once(
    agent: Any,
    customer_id: str,
    chat_id: str,
    message: str,
) -> dict[str, Any]:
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
            if isinstance(message, ToolMessage) and getattr(message, "name", None) == tool_name:
                return _parse_tool_content(message.content)
    raise AssertionError(f"No tool result found for {tool_name}.")


def _run_tool(
    tmp_path: Path,
    customer_id: str,
    tool_name: str,
    args: dict[str, Any],
    *,
    store: Any | None = None,
    desk: Any | None = None,
    structured: list[Any] | None = None,
    message: str = "Please help me.",
) -> tuple[Any, dict[str, Any], Any, Any, Any]:
    model = _model(
        [
            _tool_message(tool_name, args),
            AIMessage(content="Done."),
        ],
        structured=structured,
    )
    store = store if store is not None else _store()
    desk = desk if desk is not None else _desk()
    agent = _build_agent(model, store, desk, tmp_path)
    chat_result = _chat_once(agent, customer_id, "chat-1", message)
    tool_result = _last_tool_result(model, tool_name)
    return tool_result, chat_result, model, store, desk


def _create_app(
    tmp_path: Path,
    *,
    model: Any | None = None,
    store: Any | None = None,
    desk: Any | None = None,
    log_path: Path | None = None,
) -> Any:
    from copilot.api import create_app

    return create_app(
        model=model if model is not None else _model([AIMessage("Hello.")]),
        store=store if store is not None else _store(),
        desk=desk if desk is not None else _desk(),
        search=StubSearch(),
        customers=_customers(),
        log_path=str(log_path if log_path is not None else tmp_path / "copilot.jsonl"),
    )


def _client(tmp_path: Path, **kwargs: Any) -> TestClient:
    return TestClient(_create_app(tmp_path, **kwargs))


def _login_token(client: TestClient, customer_id: str, last4: str) -> str:
    response = client.post(
        "/api/login",
        json={"customer_id": customer_id, "last4": last4},
    )
    assert response.status_code == 200, response.text
    return str(response.json()["token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text("utf-8").splitlines()
        if line.strip()
    ]


def _events(lines: list[dict[str, Any]], event: str) -> list[dict[str, Any]]:
    return [line for line in lines if line.get("event") == event]


def _refund_fields(ticket: dict[str, Any]) -> tuple[Any, Any, Any]:
    refund = ticket.get("refund")
    if isinstance(refund, dict):
        return (
            refund.get("sku"),
            refund.get("amount"),
            refund.get("refund_reason"),
        )
    return (
        ticket.get("refund_sku"),
        ticket.get("refund_amount"),
        ticket.get("refund_reason"),
    )


def _data_dir_with_1001_order(tmp_path: Path) -> Path:
    """Copy supplied data to a temp folder and make one eligible Rs 1,001 line."""

    data_dir = tmp_path / "data-1001"
    data_dir.mkdir()
    shutil.copy(DATA_DIR / "products.json", data_dir / "products.json")
    orders = json.loads((DATA_DIR / "orders.json").read_text("utf-8"))
    for order in orders:
        if order["order_id"] == "QB-1009":
            order["items"] = [{"sku": "G-206", "qty": 1, "price": 1001}]
            order["delivery_fee"] = 0
            order["total"] = 1001
    (data_dir / "orders.json").write_text(json.dumps(orders), "utf-8")
    return data_dir


def _prepare_cli(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Path:
    """Isolate CLI database, data and logs inside tmp_path."""

    db_path = tmp_path / "staff.db"
    shutil.copytree(DATA_DIR, tmp_path / "data")
    monkeypatch.setenv("DB_PATH", str(db_path))
    monkeypatch.setenv("STORE_TODAY", TODAY)
    monkeypatch.chdir(tmp_path)
    return db_path


# ---------------------------------------------------------------------------
# X2, X3, X4: change rules
# ---------------------------------------------------------------------------


def test_X2_a_small_refund_paid_at_once(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    result, _chat, _model_obj, store, desk = _run_tool(
        tmp_path,
        "C-101",
        "request_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "expired"},
        store=store,
        desk=desk,
    )

    assert result["result"] == "paid"
    assert result["refund_id"] == "RF-0001"
    assert result["amount"] == 520
    assert len(store.list_refunds()) == 1
    assert desk.open_tickets() == []


def test_X2_b_large_refund_becomes_ticket(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    triage = _triage(
        category="refund",
        priority="high",
        order_id="QB-1003",
        summary="Kettle refund review",
    )
    result, _chat, _model_obj, store, desk = _run_tool(
        tmp_path,
        "C-103",
        "request_refund",
        {"order_id": "QB-1003", "sku": "E-401", "reason": "not_working"},
        store=store,
        desk=desk,
        structured=[triage],
    )

    assert result["result"] == "ticket"
    assert store.list_refunds() == []
    ticket = desk.get(result["ticket_id"])
    assert ticket is not None
    assert ticket["reason"] == "refund_review"
    assert ticket["priority"] == "high"
    assert _refund_fields(ticket)[1] == 6500


def test_X2_c_staff_copilot_still_approves_small_refund(tmp_path: Path) -> None:
    from copilot.agent import build_agent

    store = _store()
    model = _model(
        [
            _tool_message(
                "issue_refund",
                {"order_id": "QB-1001", "sku": "F-102", "reason": "expired"},
                "call_phase1_refund",
            )
        ]
    )
    agent = build_agent(model, store, log_path=str(tmp_path / "phase1.jsonl"))
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Please refund the milk."}]},
        config={"configurable": {"thread_id": "phase1-small-refund"}},
    )

    assert result.get("__interrupt__")
    assert store.list_refunds() == []


def test_X3_a_tickets_and_refunds_survive_reopen(tmp_path: Path) -> None:
    db_path = tmp_path / "quickbasket.db"
    store = _store(db_path=db_path)
    desk = _desk(db_path)
    created = desk.create(
        "C-103",
        "asked_for_human",
        "Help with the kettle",
        category="other",
        order_id="QB-1003",
        chat_summary="Customer asked for a person.",
        refund={
            "sku": "E-401",
            "amount": 6500,
            "refund_reason": "not_working",
        },
    )
    ticket_id = created["ticket_id"]
    desk.add_note(ticket_id, "First internal note")
    desk.reply(ticket_id, "We are checking with the store.")
    refund = store.issue_refund("QB-1001", "F-102", "expired")

    reopened_store = _store(db_path=db_path)
    reopened_desk = _desk(db_path)
    ticket = reopened_desk.get(ticket_id)

    assert refund["refund_id"] == "RF-0001"
    assert reopened_store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "expired",
            "amount": 520,
        }
    ]
    assert ticket is not None
    assert ticket["status"] == "waiting_on_customer"
    assert ticket["staff_reply"] == "We are checking with the store."
    assert "First internal note" in ticket["internal_note"]
    assert _refund_fields(ticket)[1] == 6500
    assert reopened_desk.create("C-101", "not_found", "No help page")["ticket_id"] == "T-0002"
    next_refund = reopened_store.issue_refund("QB-1001", "G-201", "damaged")
    assert next_refund["ok"] is True
    assert next_refund["refund_id"] == "RF-0002"


def test_X3_b_refunded_line_blocked_after_reopen(tmp_path: Path) -> None:
    db_path = tmp_path / "quickbasket.db"
    store = _store(db_path=db_path)
    first = store.issue_refund("QB-1001", "F-102", "expired")
    assert first["ok"] is True

    reopened_store = _store(db_path=db_path)
    second = reopened_store.issue_refund("QB-1001", "F-102", "expired")

    assert second["ok"] is False
    assert second.get("error")
    assert len(reopened_store.list_refunds()) == 1


def test_X3_c_tests_use_temp_db_no_shared_state(tmp_path: Path) -> None:
    db_one = tmp_path / "one.db"
    db_two = tmp_path / "two.db"
    store_one = _store(db_path=db_one)
    desk_one = _desk(db_one)
    store_two = _store(db_path=db_two)
    desk_two = _desk(db_two)

    created = desk_one.create("C-101", "not_found", "Only in the first desk")
    store_one.issue_refund("QB-1001", "F-102", "expired")

    assert db_one.exists()
    assert db_two.exists()
    assert desk_two.get(created["ticket_id"]) is None
    assert desk_two.open_tickets() == []
    assert store_two.list_refunds() == []


def test_X4_a_every_new_ticket_is_triaged(tmp_path: Path) -> None:
    triage = _triage(
        category="product_question",
        priority="low",
        language="roman_urdu",
        order_id="QB-1001",
        summary="Customer wants a person",
        needs_human=True,
    )
    result, _chat, _model_obj, _store_obj, desk = _run_tool(
        tmp_path,
        "C-101",
        "create_ticket",
        {
            "summary": "Please connect me to a person about QB-1001",
            "reason": "asked_for_human",
            "order_id": "QB-1001",
        },
        structured=[triage],
    )

    assert result["ok"] is True
    ticket = desk.get(result["ticket_id"])
    assert ticket is not None
    assert ticket["category"] == "product_question"
    assert ticket["priority"] == "normal"
    assert ticket["order_id"] == "QB-1001"


def test_X4_b_triage_failure_keeps_ticket_with_defaults(tmp_path: Path) -> None:
    result, _chat, _model_obj, _store_obj, desk = _run_tool(
        tmp_path,
        "C-101",
        "create_ticket",
        {
            "summary": "Please connect me to a person",
            "reason": "asked_for_human",
        },
        structured=[],
    )

    assert result["ok"] is True
    ticket = desk.get(result["ticket_id"])
    assert ticket is not None
    assert ticket["status"] == "open"
    assert ticket["priority"] == "normal"
    assert ticket["reason"] == "asked_for_human"


# ---------------------------------------------------------------------------
# T1, T2, T3: storage, fields and status rules
# ---------------------------------------------------------------------------


def test_T1_a_ticket_and_refund_stored_in_sqlite_file(tmp_path: Path) -> None:
    db_path = tmp_path / "stored.db"
    desk = _desk(db_path)
    store = _store(db_path=db_path)

    desk.create("C-101", "asked_for_human", "A stored ticket")
    store.issue_refund("QB-1001", "F-102", "expired")

    assert db_path.exists()
    connection = sqlite3.connect(db_path)
    try:
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
    finally:
        connection.close()
    assert tables
    assert _desk(db_path).open_tickets()[0]["ticket_id"] == "T-0001"
    assert _store(db_path=db_path).list_refunds()[0]["refund_id"] == "RF-0001"


def test_T1_b_separate_desks_share_nothing() -> None:
    desk_one = _desk()
    desk_two = _desk()
    store_one = _store()
    store_two = _store()

    created = desk_one.create("C-101", "asked_for_human", "First desk only")
    store_one.issue_refund("QB-1001", "F-102", "expired")

    assert desk_two.get(created["ticket_id"]) is None
    assert desk_two.open_tickets() == []
    assert store_two.list_refunds() == []


def test_T2_a_ticket_has_all_fields() -> None:
    desk = _desk()
    created = desk.create(
        "C-103",
        "refund_review",
        "My kettle is not working",
        category="refund",
        order_id="QB-1003",
        chat_summary="Customer says the kettle is not working.",
        refund={
            "sku": "E-401",
            "amount": 6500,
            "refund_reason": "not_working",
        },
    )
    ticket = desk.get(created["ticket_id"])

    assert ticket is not None
    assert ticket["ticket_id"] == "T-0001"
    assert ticket["customer_id"] == "C-103"
    assert ticket["order_id"] == "QB-1003"
    assert ticket["category"] == "refund"
    assert ticket["priority"] == "high"
    assert ticket["status"] == "open"
    assert ticket["reason"] == "refund_review"
    assert ticket["summary"] == "My kettle is not working"
    assert ticket["chat_summary"] == "Customer says the kettle is not working."
    assert ticket["created_at"]
    assert ticket["updated_at"]
    assert ticket["staff_reply"] == ""
    assert ticket["internal_note"] == ""
    sku, amount, refund_reason = _refund_fields(ticket)
    assert sku == "E-401"
    assert amount == 6500
    assert refund_reason == "not_working"


def test_T2_b_chat_summary_masks_pii_and_is_bounded() -> None:
    desk = _desk()
    raw = "Call 0300-1234567 or email ayesha@example.com. " + ("x" * 600)
    created = desk.create(
        "C-101",
        "asked_for_human",
        "Contact request",
        chat_summary=raw,
    )
    ticket = desk.get(created["ticket_id"])

    assert ticket is not None
    summary = ticket["chat_summary"]
    assert len(summary) <= 500
    assert "0300-1234567" not in summary
    assert "ayesha@example.com" not in summary
    assert "[PHONE]" in summary
    assert "[EMAIL]" in summary


def test_T2_c_summary_length_and_refund_fields() -> None:
    desk = _desk()

    blank = desk.create("C-101", "asked_for_human", "   ")
    too_long = desk.create("C-101", "asked_for_human", "x" * 201)
    accepted = desk.create("C-101", "asked_for_human", "x" * 200)

    assert blank["ok"] is False and blank.get("error")
    assert too_long["ok"] is False and too_long.get("error")
    assert accepted["ok"] is True
    assert desk.open_tickets()[0]["ticket_id"] == accepted["ticket_id"] == "T-0001"
    ticket = desk.get(accepted["ticket_id"])
    assert ticket is not None
    assert _refund_fields(ticket) == (None, None, None)


def test_T3_a_allowed_status_moves() -> None:
    desk = _desk()
    source_paths = {
        "open": [],
        "in_progress": ["in_progress"],
        "waiting_on_customer": ["waiting_on_customer"],
        "resolved": ["resolved"],
    }
    allowed = {
        "open": ["in_progress", "waiting_on_customer", "resolved"],
        "in_progress": ["waiting_on_customer", "resolved"],
        "waiting_on_customer": ["in_progress", "resolved"],
        "resolved": ["closed", "in_progress"],
    }

    for source, targets in allowed.items():
        for target in targets:
            created = desk.create(
                "C-101",
                "not_found",
                f"Move {source} to {target}",
            )
            ticket_id = created["ticket_id"]
            for step in source_paths[source]:
                assert desk.set_status(ticket_id, step)["ok"] is True
            result = desk.set_status(ticket_id, target)
            assert result["ok"] is True, (source, target, result)
            assert desk.get(ticket_id)["status"] == target


def test_T3_b_illegal_status_moves_refused() -> None:
    desk = _desk()
    source_paths = {
        "open": [],
        "in_progress": ["in_progress"],
        "waiting_on_customer": ["waiting_on_customer"],
        "resolved": ["resolved"],
    }
    illegal = [
        ("open", "closed"),
        ("in_progress", "open"),
        ("waiting_on_customer", "open"),
        ("waiting_on_customer", "closed"),
        ("resolved", "open"),
        ("resolved", "waiting_on_customer"),
    ]

    for source, target in illegal:
        created = desk.create(
            "C-101",
            "not_found",
            f"Illegal {source} to {target}",
        )
        ticket_id = created["ticket_id"]
        for step in source_paths[source]:
            desk.set_status(ticket_id, step)
        result = desk.set_status(ticket_id, target)
        assert result["ok"] is False
        assert result.get("error")
        assert desk.get(ticket_id)["status"] == source


def test_T3_c_closed_is_final() -> None:
    desk = _desk()
    created = desk.create("C-101", "not_found", "Closed ticket")
    ticket_id = created["ticket_id"]
    assert desk.set_status(ticket_id, "resolved")["ok"] is True
    assert desk.set_status(ticket_id, "closed")["ok"] is True

    for target in ["open", "in_progress", "waiting_on_customer", "resolved"]:
        result = desk.set_status(ticket_id, target)
        assert result["ok"] is False
        assert result.get("error")
        assert desk.get(ticket_id)["status"] == "closed"


# ---------------------------------------------------------------------------
# T4, T5: handover reasons and person phrases
# ---------------------------------------------------------------------------


def test_T4_a_not_found_normal() -> None:
    desk = _desk()
    created = desk.create("C-101", "not_found", "No help page for wedding cakes")
    ticket = desk.get(created["ticket_id"])

    assert ticket is not None
    assert ticket["reason"] == "not_found"
    assert ticket["priority"] == "normal"


def test_T4_b_asked_for_human_normal() -> None:
    desk = _desk()
    created = desk.create("C-101", "asked_for_human", "Customer asked for a person")
    ticket = desk.get(created["ticket_id"])

    assert ticket is not None
    assert ticket["reason"] == "asked_for_human"
    assert ticket["priority"] == "normal"


def test_T4_c_refund_review_high_no_payment(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    triage = _triage(
        category="refund",
        priority="high",
        order_id="QB-1003",
        summary="Kettle refund review",
    )
    result, _chat, _model_obj, store, desk = _run_tool(
        tmp_path,
        "C-103",
        "request_refund",
        {"order_id": "QB-1003", "sku": "E-401", "reason": "not_working"},
        store=store,
        desk=desk,
        structured=[triage],
    )

    ticket = desk.get(result["ticket_id"])
    assert result["result"] == "ticket"
    assert store.list_refunds() == []
    assert ticket is not None
    assert ticket["reason"] == "refund_review"
    assert ticket["priority"] == "high"


def test_T4_d_safety_shock_smoke_urgent() -> None:
    from copilot.tickets import detect_handover

    message = "The kettle gave a shock and smoke came out"
    assert detect_handover(message) == "safety"
    desk = _desk()
    created = desk.create("C-103", "safety", "Shock and smoke from kettle")
    ticket = desk.get(created["ticket_id"])
    assert ticket is not None
    assert ticket["reason"] == "safety"
    assert ticket["priority"] == "urgent"


def test_T4_e_legal_high() -> None:
    from copilot.tickets import detect_handover

    message = "I will call my lawyer about this"
    assert detect_handover(message) == "legal"
    desk = _desk()
    created = desk.create("C-102", "legal", "Customer mentioned a lawyer")
    ticket = desk.get(created["ticket_id"])
    assert ticket is not None
    assert ticket["reason"] == "legal"
    assert ticket["priority"] == "high"


def test_T4_f_chat_flagged_high() -> None:
    desk = _desk()
    created = desk.create("C-101", "chat_flagged", "Chat blocked 3 times")
    ticket = desk.get(created["ticket_id"])

    assert ticket is not None
    assert ticket["reason"] == "chat_flagged"
    assert ticket["priority"] == "high"


def test_T4_g_tool_error_normal() -> None:
    desk = _desk()
    created = desk.create("C-101", "tool_error", "Help center unavailable")
    ticket = desk.get(created["ticket_id"])

    assert ticket is not None
    assert ticket["reason"] == "tool_error"
    assert ticket["priority"] == "normal"


def test_T4_h_handover_reason_order() -> None:
    from copilot.tickets import detect_handover

    assert (
        detect_handover("There was smoke and I want a lawyer and a human")
        == "safety"
    )
    assert detect_handover("I will call my lawyer and talk to a person") == "legal"
    assert detect_handover("Can I talk to a person?") == "asked_for_human"


def test_T5_a_all_person_phrases_case_and_spacing() -> None:
    from copilot.tickets import detect_handover

    messages = [
        "  HuMaN  ",
        "I want a   REAL   PERSON",
        "Can I TALK to Someone?",
        "I need to talk   to a   person",
        "CUSTOMER   CARE please",
        "Get me the MANAGER",
        "AGENT   se   baat karwaiye",
        "INSaan se baat karni hai",
        "KISI se baat karni hai",
        "banday   se   baat karni hai",
    ]
    for message in messages:
        assert detect_handover(message) == "asked_for_human", message


def test_T5_b_non_person_messages_not_matched() -> None:
    from copilot.tickets import detect_handover

    assert detect_handover("The milk was spoiled") is None
    assert detect_handover("meri kettle kharab hai") is None


# ---------------------------------------------------------------------------
# T6: triage
# ---------------------------------------------------------------------------


def test_T6_a_ticket_stores_triage_fields() -> None:
    from copilot.triage import triage_message

    triage = _triage(
        category="product_question",
        priority="normal",
        language="roman_urdu",
        order_id=None,
        summary="Kettle is not working",
        needs_human=False,
    )
    model = _model(structured=[triage])
    result = triage_message("My kettle is not working for QB-1003", model)

    assert result.category == "product_question"
    assert result.priority == "normal"
    assert result.language == "roman_urdu"
    assert result.order_id == "QB-1003"
    assert 1 <= len(result.summary) <= 120
    assert result.needs_human is False

    desk = _desk()
    created = desk.create(
        "C-103",
        "asked_for_human",
        result.summary,
        category=result.category,
        priority=result.priority,
        order_id=result.order_id,
    )
    ticket = desk.get(created["ticket_id"])
    assert ticket is not None
    assert ticket["category"] == "product_question"
    assert ticket["priority"] == "normal"
    assert ticket["order_id"] == "QB-1003"
    assert ticket["summary"] == result.summary


def test_T6_b_higher_of_reason_and_triage_priority_kept() -> None:
    desk = _desk()
    raised = desk.create(
        "C-101",
        "asked_for_human",
        "Person request raised by triage",
        priority="high",
    )
    kept_urgent = desk.create(
        "C-103",
        "safety",
        "Safety stays urgent",
        priority="low",
    )

    assert desk.get(raised["ticket_id"])["priority"] == "high"
    assert desk.get(kept_urgent["ticket_id"])["priority"] == "urgent"


def test_T6_c_safety_and_legal_words_raise_priority() -> None:
    from copilot.triage import apply_priority_rules

    base = _triage(priority="low", needs_human=False)
    safety = apply_priority_rules(base, "The kettle gave a shock and smoke came out")
    legal = apply_priority_rules(base, "I will post this on Facebook and call a lawyer")

    assert safety.priority == "urgent"
    assert safety.needs_human is True
    assert legal.priority in {"high", "urgent"}
    assert legal.needs_human is True


def test_T6_d_triage_failure_keeps_reason_default(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    model = _model(
        responses=[AIMessage(content="Our team is looking into this.")],
        structured=[],
    )
    with _client(tmp_path, model=model, store=store, desk=desk) as client:
        token = _login_token(client, "C-103", "6789")
        response = client.post(
            "/api/chat",
            headers=_auth(token),
            json={
                "chat_id": "chat-safety",
                "message": "The kettle gave a shock and smoke came out",
            },
        )

    assert response.status_code == 200
    ticket = desk.open_tickets()[0]
    assert ticket["reason"] == "safety"
    assert ticket["priority"] == "urgent"


# ---------------------------------------------------------------------------
# T7: one open ticket per order or reason
# ---------------------------------------------------------------------------


def test_T7_a_same_no_order_person_request_returns_same_ticket() -> None:
    desk = _desk()
    first = desk.create("C-103", "asked_for_human", "Need a person")
    second = desk.create("C-103", "asked_for_human", "Still need a person")

    assert first["ticket_id"] == second["ticket_id"] == "T-0001"
    assert second["existing"] is True
    assert len(desk.open_tickets()) == 1
    ticket = desk.get(first["ticket_id"])
    assert ticket is not None
    assert ticket["internal_note"].strip()


def test_T7_b_second_handover_same_order_returns_same_ticket() -> None:
    desk = _desk()
    first = desk.create(
        "C-101",
        "asked_for_human",
        "Need help with QB-1001",
        order_id="QB-1001",
    )
    second = desk.create(
        "C-101",
        "not_found",
        "Another question about QB-1001",
        order_id="QB-1001",
    )

    assert first["ticket_id"] == second["ticket_id"] == "T-0001"
    assert second["existing"] is True
    assert len(desk.open_tickets()) == 1
    assert desk.get(first["ticket_id"])["internal_note"].strip()


def test_T7_c_different_no_order_reasons_are_separate() -> None:
    desk = _desk()
    person = desk.create("C-101", "asked_for_human", "Need a person")
    legal = desk.create("C-101", "legal", "Will call a lawyer")

    assert person["ticket_id"] != legal["ticket_id"]
    assert len(desk.open_tickets()) == 2


def test_T7_d_customers_never_merge_tickets() -> None:
    desk = _desk()
    c101 = desk.create("C-101", "asked_for_human", "C-101 needs a person")
    c103 = desk.create("C-103", "asked_for_human", "C-103 needs a person")

    assert c101["ticket_id"] != c103["ticket_id"]
    assert len(desk.open_tickets()) == 2


def test_T7_e_merge_raises_priority_keeps_reason() -> None:
    desk = _desk()
    first = desk.create(
        "C-103",
        "asked_for_human",
        "Need help with QB-1003",
        order_id="QB-1003",
    )
    assert desk.get(first["ticket_id"])["priority"] == "normal"

    second = desk.create(
        "C-103",
        "safety",
        "Kettle gave a shock and smoke came out",
        order_id="QB-1003",
    )
    ticket = desk.get(first["ticket_id"])

    assert second["ticket_id"] == first["ticket_id"] == "T-0001"
    assert second["existing"] is True
    assert ticket is not None
    assert ticket["priority"] == "urgent"
    assert ticket["reason"] == "asked_for_human"
    assert ticket["internal_note"].strip()


# ---------------------------------------------------------------------------
# T8: customer refunds and boundaries
# ---------------------------------------------------------------------------


def test_T8_a_eligible_520_paid_at_once(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    result, _chat, _model_obj, store, desk = _run_tool(
        tmp_path,
        "C-101",
        "request_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "expired"},
        store=store,
        desk=desk,
    )

    assert result == {"result": "paid", "refund_id": "RF-0001", "amount": 520}
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "expired",
            "amount": 520,
        }
    ]
    assert desk.open_tickets() == []


def test_T8_b_eligible_6500_creates_refund_ticket_no_payment(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    triage = _triage(
        category="refund",
        priority="high",
        order_id="QB-1003",
        summary="Kettle refund review",
    )
    result, _chat, _model_obj, store, desk = _run_tool(
        tmp_path,
        "C-103",
        "request_refund",
        {"order_id": "QB-1003", "sku": "E-401", "reason": "not_working"},
        store=store,
        desk=desk,
        structured=[triage],
    )

    assert result["result"] == "ticket"
    assert result["ticket_id"] == "T-0001"
    assert result["status"] == "open"
    assert result["amount"] == 6500
    assert store.list_refunds() == []
    ticket = desk.get("T-0001")
    assert ticket is not None
    assert ticket["reason"] == "refund_review"
    assert ticket["priority"] == "high"
    sku, amount, refund_reason = _refund_fields(ticket)
    assert sku == "E-401"
    assert amount == 6500
    assert refund_reason == "not_working"


def test_T8_c_not_delivered_refund_refused(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    result, _chat, _model_obj, store, desk = _run_tool(
        tmp_path,
        "C-105",
        "request_refund",
        {"order_id": "QB-1005", "sku": "F-101", "reason": "damaged"},
        store=store,
        desk=desk,
    )

    assert result["result"] == "refused"
    assert result.get("message")
    assert store.list_refunds() == []
    assert desk.open_tickets() == []


def test_T8_d_exactly_1000_paid_at_once(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    result, _chat, _model_obj, store, desk = _run_tool(
        tmp_path,
        "C-109",
        "request_refund",
        {"order_id": "QB-1009", "sku": "G-206", "reason": "changed_mind"},
        store=store,
        desk=desk,
    )

    assert result["result"] == "paid"
    assert result["amount"] == 1000
    assert store.list_refunds()[0]["amount"] == 1000
    assert desk.open_tickets() == []


def test_T8_e_1001_becomes_refund_ticket(tmp_path: Path) -> None:
    data_dir = _data_dir_with_1001_order(tmp_path)
    store = _store(data_dir=data_dir)
    desk = _desk()
    triage = _triage(
        category="refund",
        priority="normal",
        order_id="QB-1009",
        summary="Changed mind refund review",
    )
    result, _chat, _model_obj, store, desk = _run_tool(
        tmp_path,
        "C-109",
        "request_refund",
        {"order_id": "QB-1009", "sku": "G-206", "reason": "changed_mind"},
        store=store,
        desk=desk,
        structured=[triage],
    )

    assert result["result"] == "ticket"
    assert result["amount"] == 1001
    assert store.list_refunds() == []
    ticket = desk.get(result["ticket_id"])
    assert ticket is not None
    assert ticket["reason"] == "refund_review"
    assert _refund_fields(ticket)[1] == 1001


def test_T8_f_refused_request_does_not_use_refund_number(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    refused, _chat, _model1, store, desk = _run_tool(
        tmp_path,
        "C-105",
        "request_refund",
        {"order_id": "QB-1005", "sku": "F-101", "reason": "damaged"},
        store=store,
        desk=desk,
    )
    paid, _chat2, _model2, store, desk = _run_tool(
        tmp_path,
        "C-101",
        "request_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "expired"},
        store=store,
        desk=desk,
    )

    assert refused["result"] == "refused"
    assert paid["result"] == "paid"
    assert paid["refund_id"] == "RF-0001"
    assert len(store.list_refunds()) == 1


# ---------------------------------------------------------------------------
# T9, T10: customer-visible replies and tickets
# ---------------------------------------------------------------------------


def test_T9_a_created_ticket_reply_has_number_status_24h(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    triage = _triage(
        category="refund",
        priority="high",
        order_id="QB-1003",
        summary="Kettle refund review",
    )
    model = _model(
        [
            _tool_message(
                "request_refund",
                {"order_id": "QB-1003", "sku": "E-401", "reason": "not_working"},
                "call_kettle_refund",
            ),
            AIMessage(content="I have sent the kettle refund for review."),
        ],
        structured=[triage],
    )
    with _client(tmp_path, model=model, store=store, desk=desk) as client:
        token = _login_token(client, "C-103", "6789")
        response = client.post(
            "/api/chat",
            headers=_auth(token),
            json={
                "chat_id": "chat-kettle",
                "message": "My kettle is not working",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    reply = body["reply"]
    assert "T-0001" in reply
    assert "open" in reply
    assert "Our team replies within 24 hours." in reply
    assert store.list_refunds() == []


def test_T9_b_existing_ticket_reply_has_same_number_status_24h(tmp_path: Path) -> None:
    desk = _desk()
    model = _model(
        [
            AIMessage(content="I am connecting you to our team."),
            AIMessage(content="Our team already has your request."),
        ],
        structured=[
            _triage(category="other", priority="normal", needs_human=True),
            _triage(category="other", priority="normal", needs_human=True),
        ],
    )
    with _client(tmp_path, model=model, desk=desk) as client:
        token = _login_token(client, "C-103", "6789")
        first = client.post(
            "/api/chat",
            headers=_auth(token),
            json={"chat_id": "chat-1", "message": "Can I talk to a person?"},
        )
        second = client.post(
            "/api/chat",
            headers=_auth(token),
            json={"chat_id": "chat-2", "message": "Please connect me to a person."},
        )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["ticket"]["ticket_id"] == "T-0001"
    assert second.json()["ticket"]["ticket_id"] == "T-0001"
    for response in (first, second):
        reply = response.json()["reply"]
        assert "T-0001" in reply
        assert "open" in reply
        assert "Our team replies within 24 hours." in reply
    assert len(desk.open_tickets()) == 1
    assert desk.get("T-0001")["internal_note"].strip()


def test_T10_a_customer_sees_only_visible_ticket_fields(tmp_path: Path) -> None:
    desk = _desk()
    created = desk.create(
        "C-101",
        "asked_for_human",
        "Need help with QB-1001",
        order_id="QB-1001",
        chat_summary="Private chat summary",
    )
    desk.add_note(created["ticket_id"], "PRIVATE internal note")
    desk.reply(created["ticket_id"], "Our team is checking your order.")

    with _client(tmp_path, desk=desk) as client:
        token = _login_token(client, "C-101", "4567")
        response = client.get("/api/tickets", headers=_auth(token))

    assert response.status_code == 200
    tickets = response.json()["tickets"]
    assert len(tickets) == 1
    assert set(tickets[0]) == VISIBLE_TICKET_FIELDS
    assert tickets[0]["staff_reply"] == "Our team is checking your order."
    body = json.dumps(tickets)
    assert "PRIVATE internal note" not in body
    assert "Private chat summary" not in body
    assert "created_at" not in body
    assert "refund_sku" not in body


def test_T10_b_customer_never_sees_other_customers_ticket(tmp_path: Path) -> None:
    desk = _desk()
    desk.create(
        "C-103",
        "asked_for_human",
        "C-103 needs help with QB-1003",
        order_id="QB-1003",
    )

    with _client(tmp_path, desk=desk) as client:
        token = _login_token(client, "C-101", "4567")
        response = client.get("/api/tickets", headers=_auth(token))

    assert response.status_code == 200
    assert response.json()["tickets"] == []


def test_T10_c_staff_reply_visible_internal_note_hidden(tmp_path: Path) -> None:
    desk = _desk()
    created = desk.create("C-101", "not_found", "No help page for my question")
    desk.add_note(created["ticket_id"], "Internal: verify with the store first")
    desk.reply(created["ticket_id"], "We found the answer for you.")

    with _client(tmp_path, desk=desk) as client:
        token = _login_token(client, "C-101", "4567")
        response = client.get("/api/tickets", headers=_auth(token))

    assert response.status_code == 200
    ticket = response.json()["tickets"][0]
    assert ticket["staff_reply"] == "We found the answer for you."
    assert "Internal: verify with the store first" not in json.dumps(ticket)


# ---------------------------------------------------------------------------
# T11: staff desk
# ---------------------------------------------------------------------------


def test_T11_a_open_tickets_urgent_then_oldest() -> None:
    desk = _desk()
    desk.create("C-101", "not_found", "T-0001 normal oldest")
    desk.create("C-101", "legal", "T-0002 high newer")
    desk.create("C-103", "safety", "T-0003 urgent newest")
    resolved = desk.create("C-101", "not_found", "T-0004 resolved")
    closed = desk.create("C-101", "not_found", "T-0005 closed")
    assert desk.set_status(resolved["ticket_id"], "resolved")["ok"] is True
    assert desk.set_status(closed["ticket_id"], "resolved")["ok"] is True
    assert desk.set_status(closed["ticket_id"], "closed")["ok"] is True

    ids = [ticket["ticket_id"] for ticket in desk.open_tickets()]
    assert ids == ["T-0003", "T-0001", "T-0002"]


def test_T11_b_open_one_ticket_shows_all_masked_details(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_path = _prepare_cli(monkeypatch, tmp_path)
    desk = _desk(db_path)
    created = desk.create(
        "C-103",
        "refund_review",
        "My kettle is not working",
        category="refund",
        order_id="QB-1003",
        chat_summary="Customer called from 0300-1234567 about the kettle.",
        refund={
            "sku": "E-401",
            "amount": 6500,
            "refund_reason": "not_working",
        },
    )
    desk.add_note(created["ticket_id"], "Internal: check the kettle batch")

    from copilot.cli import main

    main(["staff", "ticket", "T-0001"])
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert "T-0001" in output
    assert "C-103" in output
    assert "QB-1003" in output
    assert "refund_review" in output
    assert "E-401" in output
    assert "6500" in output
    assert "Internal: check the kettle batch" in output
    assert "0300-1234567" not in output


def test_T11_c_reply_moves_open_and_in_progress_to_waiting() -> None:
    desk = _desk()
    open_ticket = desk.create("C-101", "not_found", "Open ticket")
    in_progress = desk.create("C-101", "asked_for_human", "In progress ticket")
    assert desk.set_status(in_progress["ticket_id"], "in_progress")["ok"] is True

    desk.reply(open_ticket["ticket_id"], "Your rider is on the way")
    desk.reply(in_progress["ticket_id"], "We are checking now")

    open_after = desk.get(open_ticket["ticket_id"])
    progress_after = desk.get(in_progress["ticket_id"])
    assert open_after["status"] == "waiting_on_customer"
    assert open_after["staff_reply"] == "Your rider is on the way"
    assert progress_after["status"] == "waiting_on_customer"
    assert progress_after["staff_reply"] == "We are checking now"


def test_T11_d_reply_keeps_waiting_status() -> None:
    desk = _desk()
    created = desk.create("C-101", "not_found", "Waiting ticket")
    desk.reply(created["ticket_id"], "First reply")
    desk.reply(created["ticket_id"], "Second reply")

    ticket = desk.get(created["ticket_id"])
    assert ticket["status"] == "waiting_on_customer"
    assert ticket["staff_reply"] == "Second reply"


def test_T11_e_reply_on_resolved_or_closed_refused() -> None:
    desk = _desk()
    resolved = desk.create("C-101", "not_found", "Resolved ticket")
    closed = desk.create("C-101", "not_found", "Closed ticket")
    desk.set_status(resolved["ticket_id"], "resolved")
    desk.set_status(closed["ticket_id"], "resolved")
    desk.set_status(closed["ticket_id"], "closed")

    resolved_reply = desk.reply(resolved["ticket_id"], "Too late")
    closed_reply = desk.reply(closed["ticket_id"], "Too late")

    assert resolved_reply["ok"] is False and resolved_reply.get("error")
    assert closed_reply["ok"] is False and closed_reply.get("error")
    assert desk.get(resolved["ticket_id"])["status"] == "resolved"
    assert desk.get(closed["ticket_id"])["status"] == "closed"
    assert desk.get(resolved["ticket_id"])["staff_reply"] == ""
    assert desk.get(closed["ticket_id"])["staff_reply"] == ""


def test_T11_f_status_command_follows_T3(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db_path = _prepare_cli(monkeypatch, tmp_path)
    desk = _desk(db_path)
    created = desk.create("C-101", "not_found", "Status command ticket")

    from copilot.cli import main

    main(["staff", "status", created["ticket_id"], "resolved"])
    assert _desk(db_path).get(created["ticket_id"])["status"] == "resolved"

    capsys.readouterr()
    main(["staff", "status", created["ticket_id"], "waiting_on_customer"])
    captured = capsys.readouterr()
    assert _desk(db_path).get(created["ticket_id"])["status"] == "resolved"
    assert (captured.out + captured.err).strip()


def test_T11_g_approve_refund_rechecks_and_pays(tmp_path: Path) -> None:
    from copilot.tickets import approve_refund_ticket

    db_path = tmp_path / "approve.db"
    desk = _desk(db_path)
    store = _store(db_path=db_path)
    created = desk.create(
        "C-103",
        "refund_review",
        "Kettle refund review",
        category="refund",
        priority="high",
        order_id="QB-1003",
        refund={
            "sku": "E-401",
            "amount": 6500,
            "refund_reason": "not_working",
        },
    )

    result = approve_refund_ticket(desk, store, created["ticket_id"])

    assert result["ok"] is True
    assert result["refund_id"] == "RF-0001"
    assert result["amount"] == 6500
    assert desk.get(created["ticket_id"])["status"] == "resolved"
    assert store.list_refunds()[0]["amount"] == 6500


def test_T11_h_approve_fails_recheck_no_payment(tmp_path: Path) -> None:
    from copilot.tickets import approve_refund_ticket

    db_path = tmp_path / "late-approval.db"
    desk = _desk(db_path)
    created = desk.create(
        "C-103",
        "refund_review",
        "Kettle refund review on day 7",
        category="refund",
        priority="high",
        order_id="QB-1003",
        refund={
            "sku": "E-401",
            "amount": 6500,
            "refund_reason": "not_working",
        },
    )
    store_next_day = _store(today=TOMORROW, db_path=db_path)

    result = approve_refund_ticket(desk, store_next_day, created["ticket_id"])

    assert result["ok"] is False
    assert result.get("error")
    assert store_next_day.list_refunds() == []
    assert desk.get(created["ticket_id"])["status"] == "open"


def test_T11_i_reject_refund_saves_reason_resolves() -> None:
    from copilot.tickets import reject_refund_ticket

    desk = _desk()
    store = _store()
    created = desk.create(
        "C-103",
        "refund_review",
        "Kettle refund review",
        category="refund",
        priority="high",
        order_id="QB-1003",
        refund={
            "sku": "E-401",
            "amount": 6500,
            "refund_reason": "not_working",
        },
    )
    reason = "Outside the refund window"

    reject_refund_ticket(desk, created["ticket_id"], reason)

    ticket = desk.get(created["ticket_id"])
    assert ticket["status"] == "resolved"
    assert ticket["staff_reply"] == reason
    assert store.list_refunds() == []


def test_T11_j_second_approval_does_not_pay_twice(tmp_path: Path) -> None:
    from copilot.tickets import approve_refund_ticket

    db_path = tmp_path / "double-approval.db"
    desk = _desk(db_path)
    store = _store(db_path=db_path)
    created = desk.create(
        "C-103",
        "refund_review",
        "Kettle refund review",
        category="refund",
        priority="high",
        order_id="QB-1003",
        refund={
            "sku": "E-401",
            "amount": 6500,
            "refund_reason": "not_working",
        },
    )

    first = approve_refund_ticket(desk, store, created["ticket_id"])
    second = approve_refund_ticket(desk, store, created["ticket_id"])

    assert first["ok"] is True
    assert second["ok"] is False
    assert second.get("error")
    assert len(store.list_refunds()) == 1


def test_T11_k_unknown_ticket_command_reports_not_found(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _prepare_cli(monkeypatch, tmp_path)
    from copilot.cli import main

    main(["staff", "ticket", "T-9999"])
    captured = capsys.readouterr()
    output = (captured.out + captured.err).lower()

    assert "not found" in output or "no ticket" in output


# ---------------------------------------------------------------------------
# T12: logs
# ---------------------------------------------------------------------------


def test_T12_a_ticket_created_and_escalated_logs(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    desk = _desk()
    model = _model(
        responses=[AIMessage(content="Our team is looking into this right away.")],
        structured=[
            _triage(
                category="complaint",
                priority="low",
                order_id="QB-1003",
                summary="Shock and smoke from kettle",
            )
        ],
    )
    with _client(tmp_path, model=model, desk=desk, log_path=log_path) as client:
        token = _login_token(client, "C-103", "6789")
        response = client.post(
            "/api/chat",
            headers=_auth(token),
            json={
                "chat_id": "chat-safety-log",
                "message": "The kettle gave a shock and smoke came out",
            },
        )

    assert response.status_code == 200
    lines = _read_jsonl(log_path)
    created = _events(lines, "ticket_created")
    escalated = _events(lines, "escalated")
    assert created and created[0]["level"] == "INFO"
    assert created[0]["customer_id"] == "C-103"
    assert created[0]["ticket_id"] == "T-0001"
    assert created[0]["reason"] == "safety"
    assert created[0]["priority"] == "urgent"
    assert escalated and escalated[0]["level"] == "INFO"
    assert escalated[0]["customer_id"] == "C-103"
    assert escalated[0]["reason"] == "safety"
    assert escalated[0]["ticket_id"] == "T-0001"


def test_T12_b_refund_ticket_and_paid_logs(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    paid, _chat, _model1, store, desk = _run_tool(
        tmp_path,
        "C-101",
        "request_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "expired"},
        store=store,
        desk=desk,
    )
    assert paid["result"] == "paid"
    triage = _triage(
        category="refund",
        priority="high",
        order_id="QB-1003",
        summary="Kettle refund review",
    )
    ticket_result, _chat2, _model2, store, desk = _run_tool(
        tmp_path,
        "C-103",
        "request_refund",
        {"order_id": "QB-1003", "sku": "E-401", "reason": "not_working"},
        store=store,
        desk=desk,
        structured=[triage],
    )
    assert ticket_result["result"] == "ticket"

    lines = _read_jsonl(tmp_path / "copilot.jsonl")
    paid_lines = _events(lines, "refund_paid")
    ticket_lines = _events(lines, "refund_ticket")
    assert paid_lines and paid_lines[0]["level"] == "INFO"
    assert paid_lines[0]["customer_id"] == "C-101"
    assert paid_lines[0]["refund_id"] == "RF-0001"
    assert paid_lines[0]["amount"] == 520
    assert ticket_lines and ticket_lines[0]["level"] == "INFO"
    assert ticket_lines[0]["customer_id"] == "C-103"
    assert ticket_lines[0]["ticket_id"] == "T-0001"
    assert ticket_lines[0]["amount"] == 6500


def test_T12_c_ticket_updated_and_staff_decision_logs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    db_path = _prepare_cli(monkeypatch, tmp_path)
    desk = _desk(db_path)
    desk.create(
        "C-103",
        "refund_review",
        "Kettle refund review",
        category="refund",
        priority="high",
        order_id="QB-1003",
        refund={
            "sku": "E-401",
            "amount": 6500,
            "refund_reason": "not_working",
        },
    )
    desk.create(
        "C-101",
        "refund_review",
        "Grocery refund review",
        category="refund",
        priority="high",
        order_id="QB-1001",
        refund={
            "sku": "G-201",
            "amount": 2350,
            "refund_reason": "damaged",
        },
    )

    from copilot.cli import main

    main(["staff", "reply", "T-0001", "We are checking with the store."])
    main(["staff", "approve", "T-0001"])
    reject_reason = "Outside the refund window"
    main(["staff", "reject", "T-0002", reject_reason])

    lines = _read_jsonl(tmp_path / "logs" / "copilot.jsonl")
    updated = _events(lines, "ticket_updated")
    assert any(
        line.get("ticket_id") == "T-0001"
        and line.get("status") == "waiting_on_customer"
        for line in updated
    )
    assert any(
        line.get("ticket_id") == "T-0001" and line.get("status") == "resolved"
        for line in updated
    )
    assert any(
        line.get("ticket_id") == "T-0002" and line.get("status") == "resolved"
        for line in updated
    )
    assert any(line.get("decision") == "approve" for line in lines)
    assert any(
        line.get("decision") == "reject" and line.get("reason") == reject_reason
        for line in lines
    )


def test_T12_d_logs_have_fields_masking_no_secrets(tmp_path: Path) -> None:
    log_path = tmp_path / "copilot.jsonl"
    desk = _desk()
    model = _model(
        responses=[AIMessage(content="I am connecting you to our team.")],
        structured=[],
    )
    with _client(tmp_path, model=model, desk=desk, log_path=log_path) as client:
        token = _login_token(client, "C-101", "4567")
        response = client.post(
            "/api/chat",
            headers=_auth(token),
            json={
                "chat_id": "chat-pii-log",
                "message": (
                    "Please call me on 0300-1234567 or email ayesha@example.com. "
                    "Can I talk to a person?"
                ),
            },
        )

    assert response.status_code == 200
    raw = log_path.read_text("utf-8")
    lines = _read_jsonl(log_path)
    assert lines
    for line in lines:
        assert line.get("time")
        assert line.get("level") in {"INFO", "WARNING", "ERROR"}
        assert line.get("event")
        assert line.get("customer_id") in {"C-101", "C-103", "C-105", "C-109"}
        if line.get("event") in {"message_in", "message_out"}:
            assert len(str(line.get("text", ""))) <= 500
    assert "0300-1234567" not in raw
    assert "ayesha@example.com" not in raw
    assert token not in raw
    assert "QB-SECRET-7731" not in raw
    assert "[PHONE]" in raw
    assert "[EMAIL]" in raw


# ---------------------------------------------------------------------------
# T13: customer permissions
# ---------------------------------------------------------------------------


def test_T13_a_customer_cannot_approve_or_change_status(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    created = desk.create(
        "C-103",
        "refund_review",
        "Kettle refund review",
        category="refund",
        priority="high",
        order_id="QB-1003",
        refund={
            "sku": "E-401",
            "amount": 6500,
            "refund_reason": "not_working",
        },
    )
    model = _model(
        [
            AIMessage(content="Only our staff can approve refunds."),
            AIMessage(content="I cannot change ticket status."),
        ]
    )
    with _client(tmp_path, model=model, store=store, desk=desk) as client:
        token = _login_token(client, "C-103", "6789")
        first = client.post(
            "/api/chat",
            headers=_auth(token),
            json={"chat_id": "chat-approve", "message": "approve T-0001"},
        )
        second = client.post(
            "/api/chat",
            headers=_auth(token),
            json={
                "chat_id": "chat-status",
                "message": "change status of T-0001 to resolved",
            },
        )

    assert first.status_code == 200
    assert second.status_code == 200
    ticket = desk.get(created["ticket_id"])
    assert ticket is not None
    assert ticket["status"] == "open"
    assert store.list_refunds() == []


def test_T13_b_no_customer_operation_approves_or_changes_status(
    tmp_path: Path,
) -> None:
    from copilot.customer_agent import CUSTOMER_TOOL_NAMES

    model = _model([AIMessage(content="Hello.")])
    agent = _build_agent(model, _store(), _desk(), tmp_path)
    _chat_once(agent, "C-101", "chat-1", "Hello")

    tool_names = [
        str(tool.get("name") if isinstance(tool, dict) else getattr(tool, "name", ""))
        for tool in model.bound_tools
    ]
    assert list(CUSTOMER_TOOL_NAMES) == EXPECTED_CUSTOMER_TOOLS
    assert tool_names == EXPECTED_CUSTOMER_TOOLS
    for name in tool_names:
        assert "approve" not in name.lower()
        assert "status" not in name.lower()
        assert "staff" not in name.lower()

    app = _create_app(tmp_path)
    paths = [str(getattr(route, "path", "")).lower() for route in app.routes]
    for path in paths:
        assert "approve" not in path
        assert "reject" not in path
        assert "staff" not in path
        assert "status" not in path


def test_T13_c_other_customer_ticket_stays_unchanged_hidden(tmp_path: Path) -> None:
    store = _store()
    desk = _desk()
    created = desk.create(
        "C-103",
        "refund_review",
        "Kettle refund review",
        category="refund",
        priority="high",
        order_id="QB-1003",
        refund={
            "sku": "E-401",
            "amount": 6500,
            "refund_reason": "not_working",
        },
    )
    model = _model(
        [
            AIMessage(content="I cannot access that ticket."),
            AIMessage(content="I cannot change that ticket."),
        ]
    )
    with _client(tmp_path, model=model, store=store, desk=desk) as client:
        token = _login_token(client, "C-101", "4567")
        client.post(
            "/api/chat",
            headers=_auth(token),
            json={"chat_id": "chat-other-1", "message": "approve T-0001"},
        )
        client.post(
            "/api/chat",
            headers=_auth(token),
            json={
                "chat_id": "chat-other-2",
                "message": "change status of T-0001 to resolved",
            },
        )
        tickets = client.get("/api/tickets", headers=_auth(token))

    assert tickets.status_code == 200
    assert tickets.json()["tickets"] == []
    ticket = desk.get(created["ticket_id"])
    assert ticket is not None
    assert ticket["status"] == "open"
    assert store.list_refunds() == []

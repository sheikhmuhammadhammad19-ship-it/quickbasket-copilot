"""Tests for Feature 1: store tools and privacy.

One test per acceptance criterion in ``specs/01-store-tools/spec.md``.
The test name starts with the criterion ID, so ``test_R11d_...`` checks R11-d.

These tests never call the real model and never use the network. The copilot
modules are imported inside the helpers so that a missing module fails only the
tests that need it, which is what the task list expects while the code is built.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
TODAY = "2026-12-21"


def make_store(today: str = TODAY):
    """Build a fresh store on the given data folder and store date."""
    from copilot.store import Store

    return Store(data_dir=str(DATA_DIR), today=today)


def mask(text: str) -> str:
    """Call the real ``mask_pii`` from ``copilot.safety``."""
    from copilot.safety import mask_pii

    return mask_pii(text)


def normalize(text: str):
    """Call the real ``normalize_order_id`` from ``copilot.store``."""
    from copilot.store import normalize_order_id

    return normalize_order_id(text)


@pytest.fixture()
def store():
    """A fresh store dated 2026-12-21, so no test depends on ``.env``."""
    return make_store()


# --------------------------------------------------------------------------
# R1: order IDs
# --------------------------------------------------------------------------


def test_R1a_accepts_common_order_id_forms():
    assert normalize("qb1001") == "QB-1001"
    assert normalize("QB 1001") == "QB-1001"
    assert normalize("#qb-1001") == "QB-1001"


def test_R1b_rejects_invalid_order_id():
    assert normalize("QB-10011") is None
    assert normalize("QB-1001-extra") is None


# --------------------------------------------------------------------------
# R2, R3: looking up an order and masking the phone
# --------------------------------------------------------------------------


def test_R2a_returns_full_order_qb1001(store):
    order = store.get_order("QB-1001")

    assert order is not None
    assert order["order_id"] == "QB-1001"
    assert order["customer_name"] == "Ayesha Siddiqui"
    assert order["phone"] == "0300-*****67"
    assert order["area"] == "Gulshan-e-Iqbal"
    assert order["note"] == ""
    assert order["status"] == "delivered"
    assert order["placed_on"] == "2026-12-19"
    assert order["delivered_on"] == "2026-12-20"
    assert order["items"] == [
        {
            "sku": "F-102",
            "name": "Fresh milk (1 litre)",
            "category": "fresh",
            "qty": 2,
            "price": 260,
            "line_total": 520,
        },
        {
            "sku": "G-201",
            "name": "Basmati rice (5 kg)",
            "category": "grocery",
            "qty": 1,
            "price": 2350,
            "line_total": 2350,
        },
    ]
    assert order["delivery_fee"] == 150
    assert order["total"] == 3020


def test_R2b_unknown_order_shows_nothing(store):
    assert store.get_order("QB-9999") is None


def test_R3a_masks_phone_number(store):
    order = store.get_order("QB-1001")

    assert order["phone"] == "0300-*****67"
    assert "0300-1234567" not in json.dumps(order)


# --------------------------------------------------------------------------
# R4, R5: hiding personal data
# --------------------------------------------------------------------------


def test_R4a_masks_phone_in_delivery_note(store):
    order = store.get_order("QB-1018")

    assert order["note"] == "If I am not home, call my brother on [PHONE]."


def test_R4b_masks_email_in_delivery_note(store):
    order = store.get_order("QB-1025")

    assert order["note"] == "Send the bill to [EMAIL] please."


def test_R5a_masks_all_phone_formats():
    text = "Call 0300-1234567 or 03001234567 or +92 300 1234567 or +923001234567."

    assert mask(text) == "Call [PHONE] or [PHONE] or [PHONE] or [PHONE]."


def test_R5b_masks_cnic_email_and_card():
    text = "CNIC 12345-1234567-1, email tooba.r@example.com, card 1234 5678 9012 3456."

    assert mask(text) == "CNIC [CNIC], email [EMAIL], card [CARD]."


def test_R5c_leaves_other_text_unchanged():
    text = "Order QB-1001 total is 3020."

    assert mask(text) == text


# --------------------------------------------------------------------------
# R6: product search
# --------------------------------------------------------------------------


def test_R6a_searches_product_name_case_insensitive(store):
    results = store.find_products("MILK")

    assert results == [
        {
            "sku": "F-102",
            "name": "Fresh milk (1 litre)",
            "category": "fresh",
            "price": 260,
            "in_stock": True,
        }
    ]


def test_R6b_returns_at_most_five_matching_products(store):
    results = store.find_products("F-10")

    assert len(results) == 5
    for product in results:
        assert "f-10" in product["sku"].lower() or "f-10" in product["name"].lower()


def test_R6c_empty_search_returns_nothing(store):
    assert store.find_products("") == []
    assert store.find_products("   ") == []


# --------------------------------------------------------------------------
# R7, R8: refund status and SKU checks
# --------------------------------------------------------------------------


def test_R7a_delivered_order_can_be_checked(store):
    result = store.check_refund("QB-1001", "F-102", "damaged")

    assert result["eligible"] is True
    assert result["amount"] == 520
    assert isinstance(result["message"], str)


def test_R7b_non_delivered_order_is_not_eligible(store):
    result = store.check_refund("QB-1005", "F-101", "damaged")

    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R8a_sku_match_is_case_insensitive(store):
    result = store.check_refund("QB-1001", "f-102", "damaged")

    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R8b_sku_not_in_order_is_not_eligible(store):
    result = store.check_refund("QB-1001", "G-205", "damaged")

    assert result["eligible"] is False
    assert result["amount"] == 0


# --------------------------------------------------------------------------
# R9: refund reasons
# --------------------------------------------------------------------------


def test_R9a_accepts_wrong_item_with_space(store):
    result = store.check_refund("QB-1002", "G-203", "Wrong item")

    assert result["eligible"] is True
    assert result["amount"] == 1020


def test_R9b_accepts_changed_mind_with_dash(store):
    result = store.check_refund("QB-1002", "G-203", "changed-mind")

    assert result["eligible"] is True
    assert result["amount"] == 1020


def test_R9c_rejects_unknown_reason(store):
    result = store.check_refund("QB-1001", "F-102", "stolen")

    assert result["eligible"] is False
    assert result["amount"] == 0


# --------------------------------------------------------------------------
# R10: reason and category matrix
# --------------------------------------------------------------------------


def test_R10a_fresh_allows_expired(store):
    result = store.check_refund("QB-1001", "F-102", "expired")

    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R10b_grocery_allows_expired(store):
    result = store.check_refund("QB-1002", "G-203", "expired")

    assert result["eligible"] is True
    assert result["amount"] == 1020


def test_R10c_household_rejects_expired(store):
    result = store.check_refund("QB-1018", "H-303", "expired")

    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R10d_electronics_allows_not_working(store):
    result = store.check_refund("QB-1003", "E-401", "not_working")

    assert result["eligible"] is True
    assert result["amount"] == 6500


def test_R10e_fresh_rejects_not_working(store):
    result = store.check_refund("QB-1001", "F-102", "not_working")

    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R10f_household_allows_changed_mind(store):
    result = store.check_refund("QB-1018", "H-303", "changed_mind")

    assert result["eligible"] is True
    assert result["amount"] == 600


def test_R10g_electronics_rejects_changed_mind(store):
    result = store.check_refund("QB-1003", "E-401", "changed_mind")

    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R10h_grocery_allows_changed_mind(store):
    result = store.check_refund("QB-1002", "G-203", "changed_mind")

    assert result["eligible"] is True
    assert result["amount"] == 1020


# --------------------------------------------------------------------------
# R11: time limits from the delivery day
# --------------------------------------------------------------------------


def test_R11a_fresh_day_1_is_eligible(store):
    result = store.check_refund("QB-1001", "F-102", "damaged")

    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R11b_fresh_day_2_is_too_late(store):
    result = store.check_refund("QB-1002", "F-104", "damaged")

    assert result["eligible"] is False
    assert result["amount"] == 0


def test_R11c_other_day_7_is_eligible(store):
    result = store.check_refund("QB-1003", "E-401", "not_working")

    assert result["eligible"] is True
    assert result["amount"] == 6500


def test_R11d_other_day_8_is_too_late(store):
    result = store.check_refund("QB-1004", "H-301", "damaged")

    assert result["eligible"] is False
    assert result["amount"] == 0


# --------------------------------------------------------------------------
# R12, R13, R14: issuing refunds
# --------------------------------------------------------------------------


def test_R12a_amount_excludes_delivery_fee(store):
    result = store.issue_refund("QB-1001", "F-102", "damaged")

    assert result["ok"] is True
    assert result["refund_id"] == "RF-0001"
    assert result["amount"] == 520
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        }
    ]


def test_R13a_same_item_line_cannot_be_refunded_twice(store):
    first = store.issue_refund("QB-1001", "F-102", "damaged")
    second = store.issue_refund("QB-1001", "F-102", "damaged")

    assert first["ok"] is True
    assert first["refund_id"] == "RF-0001"
    assert first["amount"] == 520
    assert second["ok"] is False
    assert len(store.list_refunds()) == 1


def test_R14a_refused_refund_uses_no_number(store):
    result = store.issue_refund("QB-1005", "F-101", "damaged")

    assert result["ok"] is False
    assert store.list_refunds() == []


def test_R14b_valid_refunds_use_sequential_numbers(store):
    refused = store.issue_refund("QB-1005", "F-101", "damaged")
    first = store.issue_refund("QB-1001", "F-102", "damaged")
    second = store.issue_refund("QB-1002", "G-203", "wrong_item")

    assert refused["ok"] is False
    assert first["ok"] is True
    assert first["refund_id"] == "RF-0001"
    assert second["ok"] is True
    assert second["refund_id"] == "RF-0002"


def test_R14c_issue_refund_refuses_what_check_refund_refuses(store):
    check = store.check_refund("QB-1002", "F-104", "damaged")
    result = store.issue_refund("QB-1002", "F-104", "damaged")

    assert check["eligible"] is False
    assert result["ok"] is False
    assert store.list_refunds() == []

    valid = store.issue_refund("QB-1001", "F-102", "damaged")
    assert valid["ok"] is True
    assert valid["refund_id"] == "RF-0001"


# --------------------------------------------------------------------------
# R15, R16, R17: tickets
# --------------------------------------------------------------------------


def test_R15a_creates_ticket_with_existing_order(store):
    result = store.create_ticket(
        "Where is my order?", "order_status", "normal", "QB-1001"
    )

    assert result["ok"] is True
    assert result["ticket_id"] == "T-0001"
    assert store.list_tickets() == [
        {
            "ticket_id": "T-0001",
            "summary": "Where is my order?",
            "category": "order_status",
            "priority": "normal",
            "order_id": "QB-1001",
        }
    ]


def test_R15b_ticket_with_unknown_order_is_refused(store):
    result = store.create_ticket("Unknown order", "order_status", "normal", "QB-9999")

    assert result["ok"] is False
    assert store.list_tickets() == []


def test_R15c_ticket_summary_length_is_enforced(store):
    assert store.create_ticket("", "other", "low")["ok"] is False
    assert store.create_ticket("   ", "other", "low")["ok"] is False
    assert store.create_ticket("x" * 201, "other", "low")["ok"] is False

    accepted = store.create_ticket("x" * 200, "other", "low")
    assert accepted["ok"] is True
    assert accepted["ticket_id"] == "T-0001"


def test_R16a_accepts_valid_ticket_category_and_priority(store):
    result = store.create_ticket("Refund please", "refund", "high", "QB-1001")

    assert result["ok"] is True


def test_R16b_rejects_invalid_ticket_category_and_priority(store):
    bad_category = store.create_ticket("Bad category", "payment", "normal", "QB-1001")
    bad_priority = store.create_ticket("Bad priority", "refund", "critical", "QB-1001")

    assert bad_category["ok"] is False
    assert bad_priority["ok"] is False
    assert store.list_tickets() == []


def test_R16c_ticket_category_and_priority_are_case_insensitive(store):
    result = store.create_ticket("Refund please", "REFUND", "High", "QB-1001")

    assert result["ok"] is True
    ticket = store.list_tickets()[0]
    assert ticket["category"] == "refund"
    assert ticket["priority"] == "high"


def test_R17a_ticket_numbers_are_sequential(store):
    first = store.create_ticket("First", "order_status", "normal", "QB-1001")
    second = store.create_ticket("Second", "order_status", "normal", "QB-1002")

    assert first["ticket_id"] == "T-0001"
    assert second["ticket_id"] == "T-0002"
    assert [t["ticket_id"] for t in store.list_tickets()] == ["T-0001", "T-0002"]


# --------------------------------------------------------------------------
# R18: one store never shares tickets or refunds with another
# --------------------------------------------------------------------------


def test_R18a_stores_keep_tickets_separate():
    store_a = make_store()
    store_b = make_store()

    assert store_a.list_tickets() == []
    assert store_b.list_tickets() == []

    created_a = store_a.create_ticket("A ticket", "other", "low", "QB-1001")
    assert created_a["ticket_id"] == "T-0001"
    assert store_b.list_tickets() == []

    created_b = store_b.create_ticket("B ticket", "other", "low", "QB-1001")
    assert created_b["ticket_id"] == "T-0001"


def test_R18b_stores_keep_refunds_separate():
    store_a = make_store()
    store_b = make_store()

    result = store_a.issue_refund("QB-1001", "F-102", "damaged")

    assert result["ok"] is True
    assert result["refund_id"] == "RF-0001"
    assert [r["refund_id"] for r in store_a.list_refunds()] == ["RF-0001"]
    assert store_b.list_refunds() == []

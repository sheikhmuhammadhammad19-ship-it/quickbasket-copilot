"""Customer identity helpers and assistant for QuickBasket customers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def load_customers(path: str | Path = "data/customers.json") -> dict[str, dict[str, Any]]:
    """Load customer records keyed by customer ID from the given JSON file."""

    with Path(path).open(encoding="utf-8") as handle:
        records = json.load(handle)
    if not isinstance(records, list):
        raise ValueError(f"{path} must contain a JSON list.")
    return {
        str(record["customer_id"]): record
        for record in records
        if isinstance(record, dict) and record.get("customer_id")
    }


def check_login(customers: dict[str, dict[str, Any]], customer_id: str, last4: str) -> bool:
    """Return True only for an existing customer ID with matching phone suffix."""

    customer = customers.get(customer_id)
    if customer is None or not isinstance(last4, str):
        return False
    phone_digits = re.sub(r"\D", "", str(customer.get("phone", "")))
    if len(phone_digits) < 4:
        return False
    return phone_digits[-4:] == last4

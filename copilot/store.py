"""Store tools for the QuickBasket support copilot (Feature 1)."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Iterator

from copilot.safety import mask_pii

_ORDER_ID_PATTERN = r"#?qb[\s-]?([0-9]{4})"
_REFUND_REASONS = frozenset(
    {"damaged", "wrong_item", "missing", "expired", "not_working", "changed_mind"}
)
_CATEGORY_REASONS = {
    "fresh": frozenset({"damaged", "wrong_item", "missing", "expired"}),
    "grocery": frozenset(
        {"damaged", "wrong_item", "missing", "expired", "changed_mind"}
    ),
    "household": frozenset({"damaged", "wrong_item", "missing", "changed_mind"}),
    "electronics": frozenset({"damaged", "wrong_item", "missing", "not_working"}),
}
_TICKET_CATEGORIES = frozenset(
    {
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    }
)
_TICKET_PRIORITIES = frozenset({"low", "normal", "high", "urgent"})


def normalize_order_id(text: str) -> str | None:
    """Return the canonical ``QB-1001`` form of an order ID, or ``None``.

    Accepts ``qb1001``, ``QB 1001`` and ``#qb-1001`` (R1). The digits must be
    exactly four, so ``QB-10011`` and ``QB-1001-extra`` are not order IDs.
    """
    if not isinstance(text, str):
        return None
    match = re.fullmatch(_ORDER_ID_PATTERN, text.strip(), re.IGNORECASE)
    if match is None:
        return None
    return f"QB-{match.group(1)}"


def _normalize_reason(reason: str) -> str | None:
    """Return the canonical refund reason, or ``None`` if it is unknown (R9)."""
    if not isinstance(reason, str):
        return None
    normalized = re.sub(r"[\s-]+", "_", reason.strip().lower())
    if normalized not in _REFUND_REASONS:
        return None
    return normalized


def _mask_phone(phone: str) -> str:
    """Mask a phone number, keeping the first four and last two digits (R3)."""
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 6:
        return "*****"
    return f"{digits[:4]}-*****{digits[-2:]}"


def _load_json(path: Path) -> list[dict]:
    """Read a JSON data file and return its list of records."""
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError(f"{path} must contain a JSON list.")
    return data


class Store:
    """Store for orders, products, refunds and tickets.

    With ``db_path``, refunds and Phase 1 tickets are saved in that SQLite
    file and loaded again by a new ``Store`` on the same file. Without it,
    everything stays in memory as in Phase 1.
    """

    def __init__(
        self,
        data_dir: str | Path = "data",
        today: str | None = None,
        db_path: str | Path | None = None,
    ) -> None:
        """Load the data files and set the store date."""
        if today is None:
            from copilot.config import store_today

            today = store_today()
        self.today = today
        self.db_path: str | None = str(db_path) if db_path is not None else None
        self._memory_conn: sqlite3.Connection | None = None
        self.refunds: list[dict] = []
        self.refunded_lines: set[tuple[str, str]] = set()
        self.next_refund = 1
        self.tickets: list[dict] = []
        self.next_ticket = 1
        base = Path(data_dir)

        self.products: list[dict] = _load_json(base / "products.json")
        product_by_sku = {product["sku"].upper(): product for product in self.products}

        raw_orders = _load_json(base / "orders.json")
        self.orders: dict[str, dict] = {}
        for raw_order in raw_orders:
            enriched_items = []
            for item in raw_order["items"]:
                sku = item["sku"]
                product = product_by_sku.get(sku.upper(), {})
                qty = item["qty"]
                price = item["price"]
                enriched_items.append(
                    {
                        "sku": sku,
                        "name": product.get("name", ""),
                        "category": product.get("category", ""),
                        "qty": qty,
                        "price": price,
                        "line_total": qty * price,
                    }
                )
            order = {
                "order_id": raw_order["order_id"],
                "customer_name": raw_order["customer_name"],
                "phone": _mask_phone(raw_order["phone"]),
                "area": raw_order["area"],
                "note": raw_order["note"],
                "status": raw_order["status"],
                "placed_on": raw_order["placed_on"],
                "delivered_on": raw_order["delivered_on"],
                "items": enriched_items,
                "delivery_fee": raw_order["delivery_fee"],
                "total": raw_order["total"],
            }
            self.orders[order["order_id"]] = order

        if self.db_path is not None:
            self._load_persisted()

    @staticmethod
    def _create_schema(conn: sqlite3.Connection) -> None:
        """Create the store's SQLite tables when they are missing."""
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS refunds (
                refund_id TEXT PRIMARY KEY,
                order_id TEXT NOT NULL,
                sku TEXT NOT NULL,
                reason TEXT NOT NULL,
                amount INTEGER NOT NULL,
                UNIQUE (order_id, sku)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS phase1_tickets (
                ticket_id TEXT PRIMARY KEY,
                summary TEXT NOT NULL,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                order_id TEXT
            )
            """
        )

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection for the configured database path."""
        if self.db_path is None:
            raise RuntimeError("Store has no database path.")
        if self.db_path == ":memory:":
            if self._memory_conn is None:
                self._memory_conn = sqlite3.connect(
                    ":memory:", check_same_thread=False
                )
                self._memory_conn.row_factory = sqlite3.Row
                self._create_schema(self._memory_conn)
                self._memory_conn.commit()
            try:
                yield self._memory_conn
                self._memory_conn.commit()
            except Exception:
                self._memory_conn.rollback()
                raise
            return
        path = Path(self.db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            self._create_schema(conn)
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _load_persisted(self) -> None:
        """Load saved refunds and Phase 1 tickets and continue numbering."""
        with self._db() as conn:
            refund_rows = conn.execute(
                "SELECT refund_id, order_id, sku, reason, amount "
                "FROM refunds ORDER BY rowid"
            ).fetchall()
            ticket_rows = conn.execute(
                "SELECT ticket_id, summary, category, priority, order_id "
                "FROM phase1_tickets ORDER BY rowid"
            ).fetchall()
        self.refunds = [dict(row) for row in refund_rows]
        self.refunded_lines = {
            (refund["order_id"], refund["sku"].upper())
            for refund in self.refunds
        }
        if self.refunds:
            self.next_refund = (
                max(
                    int(refund["refund_id"].split("-")[-1])
                    for refund in self.refunds
                )
                + 1
            )
        self.tickets = [dict(row) for row in ticket_rows]
        if self.tickets:
            self.next_ticket = (
                max(
                    int(ticket["ticket_id"].split("-")[-1])
                    for ticket in self.tickets
                )
                + 1
            )

    def get_order(self, order_id: str) -> dict | None:
        """Return a fresh copy of an order, or ``None`` if it does not exist."""
        normalized = normalize_order_id(order_id)
        if normalized is None:
            return None
        order = self.orders.get(normalized)
        if order is None:
            return None
        return {
            **order,
            "note": mask_pii(order["note"]),
            "items": [dict(item) for item in order["items"]],
        }

    def find_products(self, query: str) -> list[dict]:
        """Return up to five products whose name or SKU contains the query."""
        if not isinstance(query, str):
            return []
        needle = query.strip().lower()
        if not needle:
            return []
        matches: list[dict] = []
        for product in self.products:
            if (
                needle in product["name"].lower()
                or needle in product["sku"].lower()
            ):
                matches.append(
                    {
                        "sku": product["sku"],
                        "name": product["name"],
                        "category": product["category"],
                        "price": product["price"],
                        "in_stock": product["in_stock"],
                    }
                )
                if len(matches) == 5:
                    break
        return matches

    def _validate_refund(
        self, order_id: str, sku: str, reason: str
    ) -> tuple[dict | None, int, str]:
        """Check refund rules and return the item line, amount and message."""
        normalized = normalize_order_id(order_id)
        order = self.orders.get(normalized) if normalized is not None else None
        if order is None:
            return None, 0, "Order not found."
        if order["status"] != "delivered":
            return None, 0, "Only delivered orders can receive a refund."
        normalized_sku = sku.strip().upper() if isinstance(sku, str) else ""
        item = next(
            (
                line
                for line in order["items"]
                if line["sku"].upper() == normalized_sku
            ),
            None,
        )
        if item is None:
            return None, 0, "Item not found in this order."
        normalized_reason = _normalize_reason(reason)
        if normalized_reason is None:
            return None, 0, "Unknown refund reason."
        if normalized_reason not in _CATEGORY_REASONS.get(item["category"], frozenset()):
            return None, 0, "This refund reason does not fit the item category."
        delivered_on = order["delivered_on"]
        if not delivered_on:
            return None, 0, "Order has no delivery date."
        try:
            days_since_delivery = (
                date.fromisoformat(self.today) - date.fromisoformat(delivered_on)
            ).days
        except ValueError:
            return None, 0, "Invalid delivery date."
        limit = 1 if item["category"] == "fresh" else 7
        if days_since_delivery > limit:
            return None, 0, "The refund window has passed."
        amount = item["qty"] * item["price"]
        return item, amount, "Refund is eligible."

    def check_refund(self, order_id: str, sku: str, reason: str) -> dict:
        """Check refund eligibility without issuing a refund."""
        item, amount, message = self._validate_refund(order_id, sku, reason)
        if item is None:
            return {"eligible": False, "amount": 0, "message": message}
        normalized_order_id = normalize_order_id(order_id)
        line_key = (normalized_order_id, item["sku"].upper())
        if line_key in self.refunded_lines:
            return {
                "eligible": False,
                "amount": 0,
                "message": "This item line has already been refunded.",
            }
        return {"eligible": True, "amount": amount, "message": message}

    def issue_refund(self, order_id: str, sku: str, reason: str) -> dict:
        """Issue a refund when every rule passes, using a sequential number."""
        item, amount, message = self._validate_refund(order_id, sku, reason)
        if item is None:
            return {"ok": False, "error": message}
        normalized_order_id = normalize_order_id(order_id)
        normalized_sku = sku.strip().upper()
        line_key = (normalized_order_id, normalized_sku)
        if line_key in self.refunded_lines:
            return {"ok": False, "error": "This item line has already been refunded."}
        normalized_reason = _normalize_reason(reason)
        refund_id = f"RF-{self.next_refund:04d}"
        refund = {
            "refund_id": refund_id,
            "order_id": normalized_order_id,
            "sku": item["sku"],
            "reason": normalized_reason,
            "amount": amount,
        }
        if self.db_path is not None:
            try:
                with self._db() as conn:
                    conn.execute(
                        "INSERT INTO refunds "
                        "(refund_id, order_id, sku, reason, amount) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (
                            refund["refund_id"],
                            refund["order_id"],
                            refund["sku"],
                            refund["reason"],
                            refund["amount"],
                        ),
                    )
            except sqlite3.IntegrityError:
                return {"ok": False, "error": "This item line has already been refunded."}
        self.refunds.append(refund)
        self.refunded_lines.add(line_key)
        self.next_refund += 1
        return {"ok": True, "refund_id": refund_id, "amount": amount}

    def list_refunds(self) -> list[dict]:
        """Return the refunds recorded in this store."""
        return [dict(refund) for refund in self.refunds]

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict:
        """Create a support ticket and return its sequential ticket number."""
        if not isinstance(summary, str) or not summary.strip():
            return {"ok": False, "error": "Ticket summary is required."}
        if len(summary) > 200:
            return {"ok": False, "error": "Ticket summary must be at most 200 characters."}
        if not isinstance(category, str):
            return {"ok": False, "error": "Invalid ticket category."}
        normalized_category = category.strip().lower()
        if normalized_category not in _TICKET_CATEGORIES:
            return {"ok": False, "error": "Invalid ticket category."}
        if not isinstance(priority, str):
            return {"ok": False, "error": "Invalid ticket priority."}
        normalized_priority = priority.strip().lower()
        if normalized_priority not in _TICKET_PRIORITIES:
            return {"ok": False, "error": "Invalid ticket priority."}
        normalized_order_id: str | None = None
        if order_id is not None:
            normalized_order_id = normalize_order_id(order_id)
            if normalized_order_id is None or normalized_order_id not in self.orders:
                return {"ok": False, "error": "Order not found."}
        ticket_id = f"T-{self.next_ticket:04d}"
        ticket = {
            "ticket_id": ticket_id,
            "summary": summary,
            "category": normalized_category,
            "priority": normalized_priority,
            "order_id": normalized_order_id,
        }
        if self.db_path is not None:
            with self._db() as conn:
                conn.execute(
                    "INSERT INTO phase1_tickets "
                    "(ticket_id, summary, category, priority, order_id) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        ticket["ticket_id"],
                        ticket["summary"],
                        ticket["category"],
                        ticket["priority"],
                        ticket["order_id"],
                    ),
                )
        self.tickets.append(ticket)
        self.next_ticket += 1
        return {"ok": True, "ticket_id": ticket_id}

    def list_tickets(self) -> list[dict]:
        """Return the tickets recorded in this store."""
        return [dict(ticket) for ticket in self.tickets]

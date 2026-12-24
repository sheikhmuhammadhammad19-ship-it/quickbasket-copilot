"""SQLite-backed ticket desk for QuickBasket customer tickets (Feature 6)."""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from copilot.safety import mask_pii
from copilot.triage import LEGAL_WORDS, SAFETY_WORDS

STATUSES = frozenset(
    {"open", "in_progress", "waiting_on_customer", "resolved", "closed"}
)
MOVES: dict[str, frozenset[str]] = {
    "open": frozenset({"in_progress", "waiting_on_customer", "resolved"}),
    "in_progress": frozenset({"waiting_on_customer", "resolved"}),
    "waiting_on_customer": frozenset({"in_progress", "resolved"}),
    "resolved": frozenset({"closed", "in_progress"}),
    "closed": frozenset(),
}
REASONS: dict[str, str] = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}
_PRIORITY_ORDER = {"low": 0, "normal": 1, "high": 2, "urgent": 3}
_PERSON_PHRASES: tuple[str, ...] = (
    "human",
    "real person",
    "talk to someone",
    "talk to a person",
    "to a person",
    "customer care",
    "manager",
    "agent se baat",
    "insaan se baat",
    "kisi se baat",
    "banday se baat",
)
_CATEGORIES = frozenset(
    {
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    }
)
_SUMMARY_LIMIT = 200
_CHAT_SUMMARY_LIMIT = 500


def _contains_whole_phrase(text: str, phrases: tuple[str, ...]) -> bool:
    """Return True when normalized text contains one phrase as whole words."""
    normalized = " ".join(text.lower().split())
    for phrase in phrases:
        pattern = rf"(?<!\w){re.escape(phrase)}(?!\w)"
        if re.search(pattern, normalized):
            return True
    return False


def detect_handover(text: str) -> str | None:
    """Return the handover reason for a message, or ``None``.

    Safety words (R21) win over legal or public complaint words (R22), which
    win over a request for a person (T5). Matching ignores capitals and extra
    spaces, and safety/legal words match only as whole words.
    """
    if not isinstance(text, str):
        return None
    if _contains_whole_phrase(text, SAFETY_WORDS):
        return "safety"
    if _contains_whole_phrase(text, LEGAL_WORDS):
        return "legal"
    if _contains_whole_phrase(text, _PERSON_PHRASES):
        return "asked_for_human"
    return None


class TicketDesk:
    """Ticket desk saved in SQLite, with isolated in-memory desks for tests."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        """Open the configured database and make sure the tables exist."""
        self.db_path = str(db_path)
        self._memory_conn: sqlite3.Connection | None = None
        with self._db():
            pass

    @staticmethod
    def _create_schema(conn: sqlite3.Connection) -> None:
        """Create the customer ticket table when it is missing."""
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                ticket_id TEXT PRIMARY KEY,
                customer_id TEXT NOT NULL,
                order_id TEXT,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                reason TEXT NOT NULL,
                summary TEXT NOT NULL,
                chat_summary TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                staff_reply TEXT NOT NULL DEFAULT '',
                internal_note TEXT NOT NULL DEFAULT '',
                refund_sku TEXT,
                refund_amount INTEGER,
                refund_reason TEXT
            )
            """
        )

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection for this desk's database path."""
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

    @staticmethod
    def _now() -> str:
        """Return the current local timestamp as an ISO string."""
        return datetime.now().isoformat(timespec="seconds")

    @staticmethod
    def _next_ticket_id(conn: sqlite3.Connection) -> str:
        """Derive the next ticket number from the saved rows."""
        highest = 0
        for row in conn.execute("SELECT ticket_id FROM tickets").fetchall():
            match = re.fullmatch(r"T-(\d+)", str(row["ticket_id"]))
            if match is not None:
                highest = max(highest, int(match.group(1)))
        return f"T-{highest + 1:04d}"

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
        """Create and save a ticket, returning its number, status and whether it existed."""
        if not isinstance(summary, str) or not summary.strip():
            return {"ok": False, "error": "Ticket summary is required."}
        if len(summary) > _SUMMARY_LIMIT:
            return {
                "ok": False,
                "error": "Ticket summary must be at most 200 characters.",
            }
        if not isinstance(category, str):
            return {"ok": False, "error": "Invalid ticket category."}
        normalized_category = category.strip().lower()
        if normalized_category not in _CATEGORIES:
            return {"ok": False, "error": "Invalid ticket category."}
        default_priority = REASONS.get(reason, "normal")
        given_priority = default_priority
        if priority is not None:
            if not isinstance(priority, str):
                return {"ok": False, "error": "Invalid ticket priority."}
            given_priority = priority.strip().lower()
            if given_priority not in _PRIORITY_ORDER:
                return {"ok": False, "error": "Invalid ticket priority."}
        resolved_priority = max(
            (default_priority, given_priority), key=_PRIORITY_ORDER.__getitem__
        )
        stored_chat_summary = (
            mask_pii(chat_summary) if isinstance(chat_summary, str) else ""
        )[:_CHAT_SUMMARY_LIMIT]
        refund_sku: str | None = None
        refund_amount: int | None = None
        refund_reason: str | None = None
        if isinstance(refund, dict):
            refund_sku = refund.get("sku")
            refund_amount = refund.get("amount")
            refund_reason = refund.get("refund_reason")
        now = self._now()
        with self._db() as conn:
            existing_row = self._find_open_duplicate(
                conn, customer_id, reason, order_id
            )
            if existing_row is not None:
                existing_id = str(existing_row["ticket_id"])
                existing_priority = str(existing_row["priority"])
                raised_priority = max(
                    (existing_priority, resolved_priority),
                    key=_PRIORITY_ORDER.get,
                )
                note_line = f"Additional handover ({reason}): {summary}"
                previous_note = existing_row["internal_note"] or ""
                note = (
                    f"{previous_note}\n{note_line}"
                    if previous_note
                    else note_line
                )
                conn.execute(
                    "UPDATE tickets SET priority = ?, internal_note = ?, "
                    "updated_at = ? WHERE ticket_id = ?",
                    (raised_priority, note, now, existing_id),
                )
                return {
                    "ok": True,
                    "ticket_id": existing_id,
                    "status": str(existing_row["status"]),
                    "existing": True,
                }
            ticket_id = self._next_ticket_id(conn)
            conn.execute(
                """
                INSERT INTO tickets (
                    ticket_id, customer_id, order_id, category, priority,
                    status, reason, summary, chat_summary, created_at,
                    updated_at, staff_reply, internal_note, refund_sku,
                    refund_amount, refund_reason
                )
                VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, '', '', ?, ?, ?)
                """,
                (
                    ticket_id,
                    customer_id,
                    order_id,
                    normalized_category,
                    resolved_priority,
                    reason,
                    summary,
                    stored_chat_summary,
                    now,
                    now,
                    refund_sku,
                    refund_amount,
                    refund_reason,
                ),
            )
        return {
            "ok": True,
            "ticket_id": ticket_id,
            "status": "open",
            "existing": False,
        }

    @staticmethod
    def _find_open_duplicate(
        conn: sqlite3.Connection,
        customer_id: str,
        reason: str,
        order_id: str | None,
    ) -> sqlite3.Row | None:
        """Return the open ticket a new ticket should merge into, if any."""
        if order_id is not None:
            return conn.execute(
                "SELECT * FROM tickets WHERE customer_id = ? "
                "AND status NOT IN ('resolved', 'closed') "
                "AND order_id = ? ORDER BY ticket_id LIMIT 1",
                (customer_id, order_id),
            ).fetchone()
        if reason == "not_found":
            return None
        return conn.execute(
            "SELECT * FROM tickets WHERE customer_id = ? "
            "AND status NOT IN ('resolved', 'closed') "
            "AND order_id IS NULL AND reason = ? "
            "ORDER BY ticket_id LIMIT 1",
            (customer_id, reason),
        ).fetchone()

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        """Return every saved field of a ticket, or ``None`` when unknown."""
        with self._db() as conn:
            row = conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        """Return only a customer's visible ticket fields."""
        with self._db() as conn:
            rows = conn.execute(
                "SELECT ticket_id, status, summary, order_id, staff_reply "
                "FROM tickets WHERE customer_id = ? ORDER BY ticket_id",
                (customer_id,),
            ).fetchall()
        return [
            {
                "ticket_id": row["ticket_id"],
                "status": row["status"],
                "summary": row["summary"],
                "order_id": row["order_id"],
                "staff_reply": row["staff_reply"],
            }
            for row in rows
        ]

    def open_tickets(self) -> list[dict[str, Any]]:
        """Return open tickets with urgent first, then oldest first."""
        with self._db() as conn:
            rows = conn.execute(
                "SELECT * FROM tickets WHERE status NOT IN ('resolved', 'closed') "
                "ORDER BY CASE WHEN priority = 'urgent' THEN 0 ELSE 1 END, "
                "ticket_id"
            ).fetchall()
        return [dict(row) for row in rows]

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        """Change a ticket's status when the T3 move table allows it."""
        normalized_status = status.strip().lower() if isinstance(status, str) else ""
        if normalized_status not in STATUSES:
            return {"ok": False, "error": "Invalid ticket status."}
        with self._db() as conn:
            row = conn.execute(
                "SELECT status FROM tickets WHERE ticket_id = ?", (ticket_id,)
            ).fetchone()
            if row is None:
                return {"ok": False, "error": "Ticket not found."}
            current = row["status"]
            if normalized_status not in MOVES.get(current, frozenset()):
                return {
                    "ok": False,
                    "error": (
                        f"Cannot change ticket status from {current} "
                        f"to {normalized_status}."
                    ),
                }
            conn.execute(
                "UPDATE tickets SET status = ?, updated_at = ? "
                "WHERE ticket_id = ?",
                (normalized_status, self._now(), ticket_id),
            )
        return {"ok": True}

    def add_note(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Append text to a ticket's internal note."""
        with self._db() as conn:
            row = conn.execute(
                "SELECT internal_note FROM tickets WHERE ticket_id = ?",
                (ticket_id,),
            ).fetchone()
            if row is None:
                return {"ok": False, "error": "Ticket not found."}
            existing = row["internal_note"] or ""
            note = f"{existing}\n{text}" if existing else text
            conn.execute(
                "UPDATE tickets SET internal_note = ?, updated_at = ? "
                "WHERE ticket_id = ?",
                (note, self._now(), ticket_id),
            )
        return {"ok": True}

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        """Save a staff reply and set the ticket to waiting on the customer."""
        with self._db() as conn:
            row = conn.execute(
                "SELECT status FROM tickets WHERE ticket_id = ?", (ticket_id,)
            ).fetchone()
            if row is None:
                return {"ok": False, "error": "Ticket not found."}
            if row["status"] in {"resolved", "closed"}:
                return {
                    "ok": False,
                    "error": "Cannot reply to a resolved or closed ticket.",
                }
            conn.execute(
                "UPDATE tickets SET staff_reply = ?, status = "
                "'waiting_on_customer', updated_at = ? WHERE ticket_id = ?",
                (text, self._now(), ticket_id),
            )
        return {"ok": True, "status": "waiting_on_customer"}


def approve_refund_ticket(
    desk: Any, store: Any, ticket_id: str
) -> dict[str, Any]:
    """Recheck every refund rule and pay; resolve only when payment succeeds."""
    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": "Ticket not found."}
    if ticket.get("status") in {"resolved", "closed"}:
        return {
            "ok": False,
            "error": "Ticket is already resolved or closed.",
        }
    order_id = ticket.get("order_id")
    sku = ticket.get("refund_sku")
    refund_reason = ticket.get("refund_reason")
    if not order_id or not sku or not refund_reason:
        return {"ok": False, "error": "Ticket is not a refund ticket."}
    issued = store.issue_refund(order_id, sku, refund_reason)
    if not issued.get("ok"):
        return {
            "ok": False,
            "error": issued.get("error", "Refund could not be paid."),
        }
    status_result = desk.set_status(ticket_id, "resolved")
    if not status_result.get("ok"):
        return {
            "ok": False,
            "error": status_result.get(
                "error", "Ticket could not be resolved."
            ),
        }
    return {
        "ok": True,
        "refund_id": issued.get("refund_id"),
        "amount": issued.get("amount"),
    }


def reject_refund_ticket(
    desk: Any, ticket_id: str, reason: str
) -> dict[str, Any]:
    """Save the rejection reason as the staff reply and resolve the ticket."""
    ticket = desk.get(ticket_id)
    if ticket is None:
        return {"ok": False, "error": "Ticket not found."}
    reply_result = desk.reply(ticket_id, reason)
    if not reply_result.get("ok"):
        return {
            "ok": False,
            "error": reply_result.get("error", "Ticket reply failed."),
        }
    status_result = desk.set_status(ticket_id, "resolved")
    if not status_result.get("ok"):
        return {
            "ok": False,
            "error": status_result.get(
                "error", "Ticket could not be resolved."
            ),
        }
    return {"ok": True, "status": "resolved"}

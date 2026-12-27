
"""FastAPI backend for the QuickBasket customer assistant."""

from __future__ import annotations

import os
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from copilot.config import scrub_secrets
from copilot.customer_agent import (
    _customer_order_ids,
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
)
from copilot.logs import log_event
from copilot.safety import mask_pii
from copilot.tickets import REASONS, detect_handover
from copilot.triage import safe_triage_message

_WRONG_LOGIN_DETAIL = "Wrong customer ID or digits."
_INVALID_TOKEN_DETAIL = "Invalid or missing session token."
_SAFE_ERROR_REPLY = (
    "I'm sorry, something went wrong right now. Would you like me to create "
    "a ticket for our team?"
)
_CHAT_RATE_LIMIT_DETAIL = (
    "Too many messages in a short time. Please wait a few minutes and try again."
)
_LOGIN_LOCKED_DETAIL = (
    "Too many wrong login attempts. Please wait 10 minutes and try again."
)
_TEN_MINUTES_SECONDS = 600.0
_DEFAULT_MAX_MESSAGES = 20


def _resolve_max_messages(max_messages: int | None) -> int:
    """Return the per-10-minute chat limit from the argument or setting."""

    if max_messages is not None:
        return int(max_messages)
    raw_value = (
        os.getenv("MAX_MESSAGES_PER_10_MIN", "").strip()
        or str(_DEFAULT_MAX_MESSAGES)
    )
    try:
        value = int(raw_value)
    except ValueError:
        return _DEFAULT_MAX_MESSAGES
    return value if value > 0 else _DEFAULT_MAX_MESSAGES


class LoginRequest(BaseModel):
    """Login request body with a customer ID and phone's last four digits."""

    customer_id: str
    last4: str


class ChatRequest(BaseModel):
    """Chat request body with a chat ID and customer message."""

    chat_id: str
    message: str


@dataclass(frozen=True)
class _Session:
    """Resolved customer session for a protected request."""

    customer_id: str
    token: str


def create_app(
    model: Any | None = None,
    store: Any | None = None,
    desk: Any | None = None,
    search: Any | None = None,
    customers: dict[str, dict[str, Any]] | None = None,
    log_path: str | Path = "logs/copilot.jsonl",
    frontend_origin: str | None = None,
    max_messages: int | None = None,
) -> FastAPI:
    """Create the customer assistant backend with per-app sessions."""

    app = FastAPI()
    app.state.model = model
    app.state.store = store
    app.state.desk = desk
    app.state.search = search
    app.state.customers = (
        customers if customers is not None else load_customers()
    )
    app.state.log_path = log_path
    app.state.frontend_origin = frontend_origin
    app.state.max_messages = _resolve_max_messages(max_messages)
    app.state.sessions: dict[str, str] = {}
    app.state.agent: Any | None = None
    app.state.chat_message_times: dict[str, list[float]] = {}
    app.state.login_failures: dict[str, list[float]] = {}
    app.state.login_locks: dict[str, float] = {}

    web_dir = Path(__file__).resolve().parents[1] / "web"
    configured_origin = (
        frontend_origin
        if frontend_origin is not None
        else os.getenv("FRONTEND_ORIGIN", "").strip()
    )
    if configured_origin:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[configured_origin],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    def resolve_model() -> Any:
        """Return this app's chat model, creating the configured one once."""

        if app.state.model is None:
            from copilot.config import get_model

            app.state.model = get_model()
        return app.state.model

    def get_or_build_desk() -> Any:
        """Return this app's ticket desk, building the default if needed."""

        if app.state.desk is None:
            from copilot.tickets import TicketDesk

            app.state.desk = TicketDesk(
                db_path=os.getenv("DB_PATH", "db/quickbasket.db")
            )
        return app.state.desk

    def get_or_build_agent() -> Any:
        """Return this app's customer agent, building it once from settings."""

        if app.state.agent is not None:
            return app.state.agent

        model = resolve_model()

        store = app.state.store
        if store is None:
            from copilot.config import store_today
            from copilot.store import Store

            store = Store(
                data_dir="data",
                today=store_today(),
                db_path=os.getenv("DB_PATH", "db/quickbasket.db"),
            )
            app.state.store = store

        search = app.state.search
        if search is None:
            from copilot.config import get_embeddings, get_vector_client
            from copilot.knowledge import HelpSearch

            collection = (
                os.getenv("QDRANT_COLLECTION", "quickbasket_help").strip()
                or "quickbasket_help"
            )
            try:
                min_score = float(os.getenv("MIN_SCORE", "0.6"))
            except ValueError:
                min_score = 0.6

            search = HelpSearch(
                get_vector_client(),
                get_embeddings(),
                collection=collection,
                min_score=min_score,
            )

        desk = get_or_build_desk()

        app.state.agent = build_customer_agent(
            model,
            store,
            desk,
            search,
            app.state.customers,
            log_path=app.state.log_path,
        )
        return app.state.agent

    bearer_scheme = HTTPBearer(auto_error=False)

    def require_session(
        credentials: HTTPAuthorizationCredentials | None = Depends(
            bearer_scheme
        ),
    ) -> _Session:
        """Resolve a valid Bearer token to its customer session or return 401."""

        if (
            credentials is None
            or credentials.scheme.lower() != "bearer"
            or not credentials.credentials.strip()
        ):
            raise HTTPException(
                status_code=401,
                detail=_INVALID_TOKEN_DETAIL,
            )

        token = credentials.credentials.strip()
        customer_id = app.state.sessions.get(token) if token else None

        if not customer_id:
            raise HTTPException(
                status_code=401,
                detail=_INVALID_TOKEN_DETAIL,
            )

        return _Session(customer_id=customer_id, token=token)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        """Report backend health without requiring a session."""

        return {"status": "ok"}

    @app.get("/health", include_in_schema=False)
    def health_alias() -> dict[str, str]:
        """Compatibility health route for platform health checks."""

        return health()

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        """Serve the customer web chat page."""

        return FileResponse(web_dir / "index.html")

    @app.get("/app.js", include_in_schema=False)
    def web_app_js() -> FileResponse:
        """Serve the web chat JavaScript."""

        return FileResponse(web_dir / "app.js")

    @app.get("/styles.css", include_in_schema=False)
    def web_styles_css() -> FileResponse:
        """Serve the web chat stylesheet."""

        return FileResponse(web_dir / "styles.css")

    @app.post("/api/login")
    def login(request: LoginRequest) -> dict[str, Any]:
        """Log in with customer ID and last four phone digits."""

        customer_id = request.customer_id
        now = time.monotonic()
        lock_until = app.state.login_locks.get(customer_id)
        if lock_until is not None and now >= lock_until:
            app.state.login_locks.pop(customer_id, None)
            app.state.login_failures.pop(customer_id, None)
            lock_until = None

        if lock_until is not None:
            log_event(
                app.state.log_path,
                "login",
                level="WARNING",
                customer_id=customer_id,
                ok=False,
            )
            raise HTTPException(
                status_code=429,
                detail=_LOGIN_LOCKED_DETAIL,
            )

        ok = check_login(
            app.state.customers,
            customer_id,
            request.last4,
        )

        if not ok:
            cutoff = now - _TEN_MINUTES_SECONDS
            attempts = [
                timestamp
                for timestamp in app.state.login_failures.get(customer_id, [])
                if timestamp > cutoff
            ]
            attempts.append(now)
            app.state.login_failures[customer_id] = attempts
            log_event(
                app.state.log_path,
                "login",
                level="WARNING",
                customer_id=customer_id,
                ok=False,
            )
            if len(attempts) >= 5:
                app.state.login_locks[customer_id] = (
                    now + _TEN_MINUTES_SECONDS
                )
                raise HTTPException(
                    status_code=429,
                    detail=_LOGIN_LOCKED_DETAIL,
                )
            raise HTTPException(
                status_code=401,
                detail=_WRONG_LOGIN_DETAIL,
            )

        app.state.login_failures.pop(customer_id, None)
        app.state.login_locks.pop(customer_id, None)
        log_event(
            app.state.log_path,
            "login",
            level="INFO",
            customer_id=customer_id,
            ok=True,
        )

        token = secrets.token_urlsafe(32)
        app.state.sessions[token] = customer_id
        customer = app.state.customers[customer_id]

        return {
            "token": token,
            "customer_id": customer_id,
            "name": customer.get("name", ""),
        }

    @app.post("/api/logout")
    def logout(
        session: _Session = Depends(require_session),
    ) -> dict[str, bool]:
        """Invalidate the current session token."""

        app.state.sessions.pop(session.token, None)
        return {"ok": True}

    @app.post("/api/chat")
    def chat(
        request: ChatRequest,
        session: _Session = Depends(require_session),
    ) -> dict[str, Any]:
        """Send one customer chat message and return the safe reply fields."""

        thread_id = f"{session.customer_id}:{request.chat_id}"
        now = time.monotonic()
        cutoff = now - _TEN_MINUTES_SECONDS
        timestamps = [
            timestamp
            for timestamp in app.state.chat_message_times.get(
                session.customer_id, []
            )
            if timestamp > cutoff
        ]
        if len(timestamps) >= app.state.max_messages:
            app.state.chat_message_times[session.customer_id] = timestamps
            log_event(
                app.state.log_path,
                "rate_limited",
                level="WARNING",
                customer_id=session.customer_id,
                thread_id=thread_id,
            )
            raise HTTPException(
                status_code=429,
                detail=_CHAT_RATE_LIMIT_DETAIL,
            )
        timestamps.append(now)
        app.state.chat_message_times[session.customer_id] = timestamps
        pre_ticket: dict[str, str] | None = None

        handover_reason = detect_handover(request.message)

        if handover_reason is not None:
            try:
                desk = get_or_build_desk()

                allowed_orders = _customer_order_ids(
                    app.state.customers,
                    session.customer_id,
                )

                triage = safe_triage_message(
                    request.message,
                    resolve_model(),
                )

                category = "other"
                priority: str | None = None
                order_id: str | None = None
                summary = mask_pii(request.message).strip()[:200]

                if not summary:
                    summary = "Customer requested help."

                if triage is not None:
                    category = triage.category
                    priority = triage.priority
                    summary = triage.summary

                    if (
                        triage.order_id
                        and triage.order_id in allowed_orders
                    ):
                        order_id = triage.order_id

                created = desk.create(
                    session.customer_id,
                    handover_reason,
                    summary,
                    category=category,
                    priority=priority,
                    order_id=order_id,
                    chat_summary=request.message,
                )

                if created.get("ok"):
                    ticket_id = str(created["ticket_id"])
                    status = str(created.get("status", "open"))

                    pre_ticket = {
                        "ticket_id": ticket_id,
                        "status": status,
                    }

                    stored = desk.get(ticket_id)
                    stored_priority = (
                        stored.get("priority")
                        if isinstance(stored, dict)
                        else None
                    )

                    if not created.get("existing"):
                        log_event(
                            app.state.log_path,
                            "ticket_created",
                            customer_id=session.customer_id,
                            thread_id=thread_id,
                            ticket_id=ticket_id,
                            reason=handover_reason,
                            priority=(
                                stored_priority
                                or priority
                                or REASONS.get(handover_reason, "normal")
                            ),
                        )

                    log_event(
                        app.state.log_path,
                        "escalated",
                        customer_id=session.customer_id,
                        thread_id=thread_id,
                        reason=handover_reason,
                        ticket_id=ticket_id,
                    )

            except Exception:
                pre_ticket = None

        try:
            result = chat_once(
                get_or_build_agent(),
                session.customer_id,
                request.chat_id,
                request.message,
            )
        except Exception as exc:
            error_text = scrub_secrets(mask_pii(str(exc)))
            print(
                f"CHAT ERROR: {type(exc).__name__}: {error_text}",
                flush=True,
            )
            result = {
                "reply": _SAFE_ERROR_REPLY,
                "sources": [],
                "ticket": None,
            }

        raw_reply = result.get("reply", "")

        if isinstance(raw_reply, str):
            reply = raw_reply
        elif isinstance(raw_reply, list):
            reply = "".join(
                block["text"]
                for block in raw_reply
                if (
                    isinstance(block, dict)
                    and block.get("type") == "text"
                    and isinstance(block.get("text"), str)
                )
            )
        else:
            reply = ""

        raw_sources = result.get("sources")
        sources = (
            [
                source
                for source in raw_sources
                if isinstance(source, str) and source
            ]
            if isinstance(raw_sources, list)
            else []
        )

        raw_ticket = (
            pre_ticket
            if pre_ticket is not None
            else result.get("ticket")
        )

        ticket: dict[str, str] | None = None

        if isinstance(raw_ticket, dict) and raw_ticket.get("ticket_id"):
            ticket = {
                "ticket_id": str(raw_ticket["ticket_id"]),
                "status": str(raw_ticket.get("status", "open")),
            }

        if isinstance(ticket, dict) and ticket.get("ticket_id"):
            ticket_id = str(ticket["ticket_id"])
            status = str(ticket.get("status", "open"))

            notice = (
                f"Ticket {ticket_id} is {status}. "
                "Our team replies within 24 hours."
            )

            if not (
                ticket_id in reply
                and "Our team replies within 24 hours." in reply
            ):
                reply = f"{reply.rstrip()}\n\n{notice}".strip()

        reply = scrub_secrets(reply)
        sources = [scrub_secrets(source) for source in sources]

        return {
            "chat_id": request.chat_id,
            "reply": reply,
            "sources": sources,
            "ticket": ticket,
        }

    @app.get("/api/tickets")
    def list_tickets(
        session: _Session = Depends(require_session),
    ) -> dict[str, Any]:
        """List only the authenticated customer's own tickets."""

        return {
            "tickets": get_or_build_desk().for_customer(
                session.customer_id
            )
        }

    return app

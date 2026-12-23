"""FastAPI backend for the QuickBasket customer assistant."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from copilot.customer_agent import check_login, load_customers

_WRONG_LOGIN_DETAIL = "Wrong customer ID or digits."


class LoginRequest(BaseModel):
    """Login request body with a customer ID and phone's last four digits."""

    customer_id: str
    last4: str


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
    app.state.max_messages = max_messages
    app.state.sessions: dict[str, str] = {}

    @app.post("/api/login")
    def login(request: LoginRequest) -> dict[str, Any]:
        """Log in with customer ID and last four phone digits."""

        if not check_login(
            app.state.customers, request.customer_id, request.last4
        ):
            raise HTTPException(status_code=401, detail=_WRONG_LOGIN_DETAIL)
        token = secrets.token_urlsafe(32)
        app.state.sessions[token] = request.customer_id
        customer = app.state.customers[request.customer_id]
        return {
            "token": token,
            "customer_id": request.customer_id,
            "name": customer.get("name", ""),
        }

    return app

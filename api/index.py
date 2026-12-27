"""Vercel entry point for the QuickBasket FastAPI backend."""

import os

from copilot.api import create_app

if os.getenv("VERCEL"):
    os.environ.setdefault("DB_PATH", "/tmp/quickbasket.db")
    _log_path = "/tmp/logs/copilot.jsonl"
else:
    _log_path = "logs/copilot.jsonl"

app = create_app(log_path=_log_path)

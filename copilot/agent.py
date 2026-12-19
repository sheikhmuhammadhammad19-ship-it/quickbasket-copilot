"""LangChain tools for the QuickBasket support copilot."""

from __future__ import annotations

import json
from pathlib import Path

from langchain_core.tools import BaseTool, tool

from copilot.store import Store

TOOL_NAMES = [
    "get_order",
    "find_products",
    "check_refund",
    "issue_refund",
    "create_ticket",
]


def build_tools(
    store: Store,
    log_path: str | Path = "logs/copilot.jsonl",
) -> list[BaseTool]:
    """Build the five QuickBasket tools as thin wrappers around ``store``.

    Each tool has the exact name and input names from the contract, a clear
    description of what it does, when to use it and what its inputs mean, and
    returns the store result to the model as JSON text.
    """

    @tool
    def get_order(order_id: str) -> str:
        """Look up a QuickBasket order by its order ID.

        Use this whenever staff ask about an order's status, delivery date,
        items, customer, delivery note, fee or total. Never invent order
        details; call this tool and use only what it returns.

        Args:
            order_id: The order ID in any accepted form, such as ``QB-1001``,
                ``qb1001`` or ``#qb-1001``. Returns the masked order details,
                or a not-found message when the order does not exist.
        """
        order = store.get_order(order_id)
        if order is None:
            return json.dumps({"error": "Order not found."}, ensure_ascii=False)
        return json.dumps(order, ensure_ascii=False)

    @tool
    def find_products(query: str) -> str:
        """Search QuickBasket products by part of the product name or SKU.

        Use this when staff ask what products are available, their price or
        whether an item is in stock. The search ignores capital letters and
        returns at most five matching products.

        Args:
            query: Part of a product name or SKU, for example ``MILK`` or
                ``F-102``. An empty query returns no products.
        """
        products = store.find_products(query)
        return json.dumps(products, ensure_ascii=False)

    @tool
    def check_refund(order_id: str, sku: str, reason: str) -> str:
        """Check whether an order item can be refunded and for how much.

        Use this before telling a customer a refund is possible or promising
        money. It applies the store's refund rules without issuing a refund.

        Args:
            order_id: Order ID in any accepted form, such as ``QB-1001`` or
                ``qb1001``.
            sku: SKU of the item line in that order, for example ``F-102``.
            reason: Refund reason such as ``damaged``, ``wrong_item``,
                ``missing``, ``expired``, ``not_working`` or ``changed_mind``.

        Returns eligibility, refund amount and a message.
        """
        result = store.check_refund(order_id, sku, reason)
        return json.dumps(result, ensure_ascii=False)

    @tool
    def issue_refund(order_id: str, sku: str, reason: str) -> str:
        """Issue a staff-approved refund for one item line in an order.

        Use only after ``check_refund`` says the item is eligible and only
        for the exact order ID, SKU and reason staff approved. The store
        checks every refund rule again before recording money.

        Args:
            order_id: Order ID in any accepted form, such as ``QB-1001``.
            sku: SKU of the item line to refund, for example ``F-102``.
            reason: Refund reason such as ``damaged``, ``wrong_item``,
                ``missing``, ``expired``, ``not_working`` or ``changed_mind``.

        Returns the refund ID and amount, or an error.
        """
        result = store.issue_refund(order_id, sku, reason)
        return json.dumps(result, ensure_ascii=False)

    @tool
    def create_ticket(
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> str:
        """Create a QuickBasket support ticket for staff follow-up.

        Use this when the copilot cannot solve a request itself, such as a
        cancellation, complaint or broken tool, and the customer agrees to a
        ticket.

        Args:
            summary: Short one-line description of the problem (1 to 200
                characters).
            category: One of ``order_status``, ``refund``, ``delivery_problem``,
                ``product_question``, ``complaint`` or ``other``.
            priority: One of ``low``, ``normal``, ``high`` or ``urgent``.
            order_id: Optional order ID in any accepted form; when given, the
                order must exist.

        Returns the new ticket ID or an error.
        """
        result = store.create_ticket(summary, category, priority, order_id)
        return json.dumps(result, ensure_ascii=False)

    return [
        get_order,
        find_products,
        check_refund,
        issue_refund,
        create_ticket,
    ]

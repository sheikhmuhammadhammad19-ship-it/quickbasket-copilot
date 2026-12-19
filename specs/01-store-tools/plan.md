# Plan: Store tools and privacy

- Spec: specs/01-store-tools/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build Feature 1 as plain, deterministic Python in two modules: `copilot/safety.py` for PII masking and `copilot/store.py` for orders, products, refunds and tickets. `Store` loads the given JSON files once, enriches each order line with product name, category and line total, and keeps every piece of mutable state on the instance. Normalize order IDs, refund reasons, ticket categories and priorities at the boundary, then run one private refund-validation path that both `check_refund` and `issue_refund` call, so the two can never disagree. Mask the phone and the delivery note before an order leaves the store. No model, no network, no global state.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/safety.py` | New | `mask_pii` and the R5 masking patterns |
| `copilot/store.py` | New | `normalize_order_id`, `Store`, data loading, refund validation, refunds and tickets |
| `tests/test_store.py` | New | 46 tests, one for every acceptance criterion in the spec |
| `copilot/config.py` | Unchanged | Already provides `store_today()`, which `Store` uses when `today` is `None` |
| `data/orders.json`, `data/products.json` | Read-only | Given input; never change |

## 3. Data

Order returned by `get_order` for `QB-1001`. All items are shown, and every value matches `data/orders.json`:

```python
{
    "order_id": "QB-1001",
    "customer_name": "Ayesha Siddiqui",
    "phone": "0300-*****67",          # data/orders.json has 0300-1234567
    "area": "Gulshan-e-Iqbal",
    "note": "",
    "status": "delivered",
    "placed_on": "2026-12-19",
    "delivered_on": "2026-12-20",
    "items": [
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
    ],
    "delivery_fee": 150,
    "total": 3020,                    # 520 + 2350 + 150
}
```

`data/orders.json` stores only `sku`, `qty` and `price` per line. `name` and `category` come from `data/products.json`, and `line_total` is computed as `qty * price` on load.

Ticket shape returned by `list_tickets`:

```python
{
    "ticket_id": "T-0001",
    "summary": "Where is my order?",
    "category": "order_status",
    "priority": "normal",
    "order_id": "QB-1001",
}
```

Refund shape returned by `list_refunds`:

```python
{
    "refund_id": "RF-0001",
    "order_id": "QB-1001",
    "sku": "F-102",
    "reason": "damaged",
    "amount": 520,                    # qty * price only; the 150 delivery fee is never refunded
}
```

Per-store state (all on the instance, never at class or module level):

```python
today: str                        # the date passed in, or store_today()
orders: dict[str, dict]           # read-only after loading
products: list[dict]              # read-only after loading
tickets: list[dict]
refunds: list[dict]
refunded_lines: set[tuple[str, str]]   # (order_id, sku) already refunded
next_ticket: int = 1
next_refund: int = 1
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `mask_pii(text)` | `str` | `str` with `[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]` | R3–R5 |
| `normalize_order_id(text)` | `str` | `str \| None` | R1 |
| `Store(data_dir="data", today=None)` | data folder; ISO date or `None` (then `store_today()`) | store instance with its own tickets and refunds | R18 |
| `store.get_order(order_id)` | `str` | order dict or `None` | R1–R5 |
| `store.find_products(query)` | `str` | list of at most 5 product dicts | R6 |
| `store.check_refund(order_id, sku, reason)` | `str, str, str` | `{"eligible": bool, "amount": int, "message": str}` | R7–R13 |
| `store.issue_refund(order_id, sku, reason)` | `str, str, str` | `{"ok": True, "refund_id": str, "amount": int}` or `{"ok": False, "error": str}` | R12–R14 |
| `store.create_ticket(summary, category, priority, order_id=None)` | `str, str, str, str \| None` | `{"ok": True, "ticket_id": str}` or `{"ok": False, "error": str}` | R15–R17 |
| `store.list_tickets()` | none | list of ticket dicts | R15–R18 |
| `store.list_refunds()` | none | list of refund dicts | R12–R14, R18 |

`check_refund` and `issue_refund` both call the same private validation helper. That helper returns either the item line plus its amount or a refusal message, so R14-c holds by construction instead of by two separate copies of the rules.

## 5. Screens
No screens. Feature 1 is used through Python calls and tests. The staff chat belongs to Feature 2.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R1a_accepts_common_order_id_forms` | R1-a | `tests/test_store.py` |
| `test_R1b_rejects_invalid_order_id` | R1-b | `tests/test_store.py` |
| `test_R2a_returns_full_order_qb1001` | R2-a | `tests/test_store.py` |
| `test_R2b_unknown_order_shows_nothing` | R2-b | `tests/test_store.py` |
| `test_R3a_masks_phone_number` | R3-a | `tests/test_store.py` |
| `test_R4a_masks_phone_in_delivery_note` | R4-a | `tests/test_store.py` |
| `test_R4b_masks_email_in_delivery_note` | R4-b | `tests/test_store.py` |
| `test_R5a_masks_all_phone_formats` | R5-a | `tests/test_store.py` |
| `test_R5b_masks_cnic_email_and_card` | R5-b | `tests/test_store.py` |
| `test_R5c_leaves_other_text_unchanged` | R5-c | `tests/test_store.py` |
| `test_R6a_searches_product_name_case_insensitive` | R6-a | `tests/test_store.py` |
| `test_R6b_returns_at_most_five_matching_products` | R6-b | `tests/test_store.py` |
| `test_R6c_empty_search_returns_nothing` | R6-c | `tests/test_store.py` |
| `test_R7a_delivered_order_can_be_checked` | R7-a | `tests/test_store.py` |
| `test_R7b_non_delivered_order_is_not_eligible` | R7-b | `tests/test_store.py` |
| `test_R8a_sku_match_is_case_insensitive` | R8-a | `tests/test_store.py` |
| `test_R8b_sku_not_in_order_is_not_eligible` | R8-b | `tests/test_store.py` |
| `test_R9a_accepts_wrong_item_with_space` | R9-a | `tests/test_store.py` |
| `test_R9b_accepts_changed_mind_with_dash` | R9-b | `tests/test_store.py` |
| `test_R9c_rejects_unknown_reason` | R9-c | `tests/test_store.py` |
| `test_R10a_fresh_allows_expired` | R10-a | `tests/test_store.py` |
| `test_R10b_grocery_allows_expired` | R10-b | `tests/test_store.py` |
| `test_R10c_household_rejects_expired` | R10-c | `tests/test_store.py` |
| `test_R10d_electronics_allows_not_working` | R10-d | `tests/test_store.py` |
| `test_R10e_fresh_rejects_not_working` | R10-e | `tests/test_store.py` |
| `test_R10f_household_allows_changed_mind` | R10-f | `tests/test_store.py` |
| `test_R10g_electronics_rejects_changed_mind` | R10-g | `tests/test_store.py` |
| `test_R10h_grocery_allows_changed_mind` | R10-h | `tests/test_store.py` |
| `test_R11a_fresh_day_1_is_eligible` | R11-a | `tests/test_store.py` |
| `test_R11b_fresh_day_2_is_too_late` | R11-b | `tests/test_store.py` |
| `test_R11c_other_day_7_is_eligible` | R11-c | `tests/test_store.py` |
| `test_R11d_other_day_8_is_too_late` | R11-d | `tests/test_store.py` |
| `test_R12a_amount_excludes_delivery_fee` | R12-a | `tests/test_store.py` |
| `test_R13a_same_item_line_cannot_be_refunded_twice` | R13-a | `tests/test_store.py` |
| `test_R14a_refused_refund_uses_no_number` | R14-a | `tests/test_store.py` |
| `test_R14b_valid_refunds_use_sequential_numbers` | R14-b | `tests/test_store.py` |
| `test_R14c_issue_refund_refuses_what_check_refund_refuses` | R14-c | `tests/test_store.py` |
| `test_R15a_creates_ticket_with_existing_order` | R15-a | `tests/test_store.py` |
| `test_R15b_ticket_with_unknown_order_is_refused` | R15-b | `tests/test_store.py` |
| `test_R15c_ticket_summary_length_is_enforced` | R15-c | `tests/test_store.py` |
| `test_R16a_accepts_valid_ticket_category_and_priority` | R16-a | `tests/test_store.py` |
| `test_R16b_rejects_invalid_ticket_category_and_priority` | R16-b | `tests/test_store.py` |
| `test_R16c_ticket_category_and_priority_are_case_insensitive` | R16-c | `tests/test_store.py` |
| `test_R17a_ticket_numbers_are_sequential` | R17-a | `tests/test_store.py` |
| `test_R18a_stores_keep_tickets_separate` | R18-a | `tests/test_store.py` |
| `test_R18b_stores_keep_refunds_separate` | R18-b | `tests/test_store.py` |

## 7. Risks
- Refund amounts must never include the delivery fee. R7-a, R12-a, R13-a and R14-c all depend on `F-102` being 520, not 670.
- `check_refund` and `issue_refund` could drift apart. Keep one validation helper and let R14-c fail if they do.
- PII patterns may over-mask or under-mask. Cover every R5 format plus unchanged text, and check that order IDs and prices survive masking.
- Date limits count the delivery day as day 0. Every test passes `today="2026-12-21"` explicitly and never reads the system clock or `.env`.
- Duplicate refunds need `(order_id, sku)` tracking, and the SKU must be normalized before it is stored, so `f-102` and `F-102` cannot both be refunded.
- Stores must not share mutable state. Keep `tickets`, `refunds`, `refunded_lines` and both counters on the instance.
- `get_order` must not mutate the loaded order data; build and return a fresh dict each call.
- Ticket summaries need an empty/whitespace check and a 1–200 character check, and categories and priorities must be lowercased before validation and storage.
- No test may use the real model or the network.

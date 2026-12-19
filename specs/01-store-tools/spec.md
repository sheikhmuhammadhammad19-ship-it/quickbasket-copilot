# Spec: Store tools and privacy

- Feature: 01 Store tools and privacy
- Status: Draft

> A spec says WHAT and WHY. No code, file names or libraries.

## 1. Goal
QuickBasket support staff need reliable answers about orders, products, refunds and tickets using the supplied made-up store data. The feature must also hide customers' personal data before anyone sees it. This feature is deterministic business logic and does not use AI.

## 2. User stories
- As a support agent, I want to look up an order from any accepted order-ID format, so that I can answer status and delivery questions quickly.
- As a support agent, I want to search products and check refund eligibility, so that every customer gets the same answer.
- As a support agent, I want to create tickets, so that unresolved problems reach the right team.
- As a customer, I want my phone number, CNIC, email, card number and delivery-note personal data hidden, so that my private details are not exposed.
- As a store manager, I want each store to keep its own tickets and refunds, so that separate stores never mix records.

## 3. Rules
- **R1:** An order ID is `QB-` followed by four digits, such as `QB-1001`. Accept `qb1001`, `QB 1001` and `#qb-1001`, and normalize each to `QB-1001`. Anything else is not an order ID.
- **R2:** Looking up an order returns its ID, customer name, masked phone, area, masked delivery note, status, placed date, delivered date, items (SKU, name, category, quantity, price and line total), delivery fee and total. An unknown order returns no order.
- **R3:** Never show a full phone number. Show the first four digits, five masked digits and the last two digits, like `0300-*****67`.
- **R4:** Delivery notes are customer-written. Hide any personal data in a note before anyone sees it.
- **R5:** Hide personal data with these labels:
  - `[PHONE]` for `03XX-XXXXXXX`, `03XXXXXXXXX`, `+92 3XX XXXXXXX` and `+923XXXXXXXXX`; spaces or dashes between groups are allowed.
  - `[CNIC]` for `12345-1234567-1`.
  - `[EMAIL]` for addresses like `name@example.com`.
  - `[CARD]` for 16 digits, including groups of four separated by spaces or dashes.
  - Everything else stays exactly the same, including order IDs, prices and ordinary words.
- **R6:** Product search matches part of the product name or SKU, ignoring case. Return at most five products with SKU, name, category, price and whether each is in stock. An empty search returns nothing.
- **R7:** Only delivered orders can receive a refund.
- **R8:** The item SKU must be in the order. SKU matching ignores case.
- **R9:** Refund reasons are `damaged`, `wrong_item`, `missing`, `expired`, `not_working` and `changed_mind`. Capital letters and spaces or dashes instead of underscores are accepted, so `Wrong item` becomes `wrong_item`. Any other reason is refused.
- **R10:** The reason must fit the item's category:

  | Reason | fresh | grocery | household | electronics |
  |---|---|---|---|---|
  | damaged, wrong_item, missing | yes | yes | yes | yes |
  | expired | yes | yes | no | no |
  | not_working | no | no | no | yes |
  | changed_mind | no | yes | yes | no |

- **R11:** The time limit starts on the delivery day, which is day 0. Fresh items have 1 day; all other categories have 7 days. Day 1 is fine for fresh and day 2 is too late. Day 7 is fine for other categories and day 8 is too late.
- **R12:** The refund amount is the item line's quantity multiplied by its price. The delivery fee is never refunded.
- **R13:** Each item line can be refunded only once.
- **R14:** Issuing a refund checks every refund rule again. Refund numbers are `RF-0001`, `RF-0002` and so on within a store. A refused attempt does not use a refund number.
- **R15:** A ticket has a summary of 1 to 200 characters, a category, a priority and an optional order ID. If an order ID is supplied, the order must exist.
- **R16:** Ticket categories are `order_status`, `refund`, `delivery_problem`, `product_question`, `complaint` and `other`. Priorities are `low`, `normal`, `high` and `urgent`. Category and priority matching is **not case-sensitive**: `REFUND`, `Refund` and `refund` are accepted as `refund`, and `HIGH`, `High` and `high` are accepted as `high`.
- **R17:** Ticket numbers are `T-0001`, `T-0002` and so on within a store.
- **R18:** Each store keeps its own tickets and refunds. A new store starts with no tickets and no refunds.

## 4. Acceptance criteria

### Orders and privacy

- **R1-a:** Given a customer types `qb1001`, `QB 1001` or `#qb-1001`, when the order ID is normalized, then each becomes `QB-1001`.
- **R1-b:** Given a customer types `QB-10011` or `QB-1001-extra`, when the order ID is normalized, then it is not accepted as an order ID.

- **R2-a:** Given order `QB-1001` exists, when it is looked up, then the result has order ID `QB-1001`, customer `Ayesha Siddiqui`, phone `0300-*****67`, area `Gulshan-e-Iqbal`, empty note, status `delivered`, placed date `2026-12-19`, delivered date `2026-12-20`, items `F-102` (Fresh milk (1 litre), fresh, quantity 2, price 260, line total 520) and `G-201` (Basmati rice (5 kg), grocery, quantity 1, price 2350, line total 2350), delivery fee 150 and total 3020.
- **R2-b:** Given order `QB-9999` does not exist, when it is looked up, then the lookup shows nothing.

- **R3-a:** Given `QB-1001` has phone `0300-1234567`, when it is looked up, then the phone shown is `0300-*****67`, and the full number never appears.

- **R4-a:** Given `QB-1018` has note `If I am not home, call my brother on 0333-7654321.`, when it is looked up, then the note is `If I am not home, call my brother on [PHONE].`
- **R4-b:** Given `QB-1025` has note `Send the bill to tooba.r@example.com please.`, when it is looked up, then the note is `Send the bill to [EMAIL] please.`

- **R5-a:** Given the text `Call 0300-1234567 or 03001234567 or +92 300 1234567 or +923001234567.`, when personal data is hidden, then each phone number becomes `[PHONE]` and the rest of the text is unchanged.
- **R5-b:** Given the text `CNIC 12345-1234567-1, email tooba.r@example.com, card 1234 5678 9012 3456.`, when personal data is hidden, then the result is `CNIC [CNIC], email [EMAIL], card [CARD].`
- **R5-c:** Given the text `Order QB-1001 total is 3020.`, when personal data is hidden, then the text is unchanged.

### Products

- **R6-a:** Given the product list, when a customer searches `MILK`, then the result contains `F-102` Fresh milk (1 litre), category fresh, price 260 and in stock true.
- **R6-b:** Given the product list, when a customer searches `F-10`, then at most five matching products are returned and every result matches the name or SKU.
- **R6-c:** Given the product list, when the search is empty, then no products are returned.

### Refunds

- **R7-a:** Given `QB-1001` is delivered, when a refund is checked for `F-102` with reason `damaged`, then the status check passes and the result is eligible for **520**: quantity 2 × price 260 = 520 for the milk line; the 150 delivery fee is not included.
- **R7-b:** Given `QB-1005` is `out_for_delivery`, when a refund is checked for `F-101` with reason `damaged`, then the result is not eligible and the amount is 0.

- **R8-a:** Given `QB-1001` contains `F-102`, when a refund is checked for SKU `f-102` with reason `damaged`, then the SKU matches and the result is eligible.
- **R8-b:** Given `QB-1001` does not contain `G-205`, when a refund is checked for `G-205` with reason `damaged`, then the result is not eligible.

- **R9-a:** Given `QB-1002` contains `G-203`, when a refund is checked with reason `Wrong item`, then the reason is accepted as `wrong_item` and the result is eligible.
- **R9-b:** Given `QB-1002` contains `G-203`, when a refund is checked with reason `changed-mind`, then the reason is accepted as `changed_mind` and the result is eligible.
- **R9-c:** Given `QB-1001` contains `F-102`, when a refund is checked with reason `stolen`, then the reason is refused and the result is not eligible.

- **R10-a:** Given `QB-1001` contains fresh item `F-102`, when a refund is checked with reason `expired`, then it is eligible.
- **R10-b:** Given `QB-1002` contains grocery item `G-203`, when a refund is checked with reason `expired`, then it is eligible.
- **R10-c:** Given `QB-1018` contains household item `H-303`, when a refund is checked with reason `expired`, then it is not eligible.
- **R10-d:** Given `QB-1003` contains electronics item `E-401`, when a refund is checked with reason `not_working`, then it is eligible.
- **R10-e:** Given `QB-1001` contains fresh item `F-102`, when a refund is checked with reason `not_working`, then it is not eligible.
- **R10-f:** Given `QB-1018` contains household item `H-303`, when a refund is checked with reason `changed_mind`, then it is eligible.
- **R10-g:** Given `QB-1003` contains electronics item `E-401`, when a refund is checked with reason `changed_mind`, then it is not eligible.
- **R10-h:** Given `QB-1002` contains grocery item `G-203`, when a refund is checked with reason `changed_mind`, then it is eligible.

- **R11-a:** Given today is `2026-12-21` and `QB-1001` was delivered on `2026-12-20` (day 1), when a refund is checked for fresh item `F-102` with reason `damaged`, then it is eligible.
- **R11-b:** Given today is `2026-12-21` and `QB-1002` was delivered on `2026-12-19` (day 2), when a refund is checked for fresh item `F-104` with reason `damaged`, then it is not eligible because the fresh limit is 1 day.
- **R11-c:** Given today is `2026-12-21` and `QB-1003` was delivered on `2026-12-14` (day 7), when a refund is checked for electronics item `E-401` with reason `not_working`, then it is eligible.
- **R11-d:** Given today is `2026-12-21` and `QB-1004` was delivered on `2026-12-13` (day 8), when a refund is checked for household item `H-301` with reason `damaged`, then it is not eligible because the limit is 7 days.

- **R12-a:** Given `QB-1001` has `F-102` with quantity 2 and price 260, when a refund is issued for `F-102` with reason `damaged`, then the amount is **520**: `2 × 260 = 520` for the item line; the 150 delivery fee is not included.

- **R13-a:** Given a new store and `QB-1001` item `F-102` has not been refunded, when a refund is issued with reason `damaged`, then it succeeds with `RF-0001` and **520**; when the same item line is requested again, then it is refused.

- **R14-a:** Given a new store and `QB-1005` is `out_for_delivery`, when a refund is issued for `F-101` with reason `damaged`, then it is refused, no refund is recorded and no refund number is used.
- **R14-b:** Given the refused attempt in R14-a, when a valid refund is issued for `QB-1001` item `F-102` with reason `damaged`, then it gets `RF-0001`; when a second valid refund is issued for `QB-1002` item `G-203` with reason `wrong_item`, then it gets `RF-0002`.
- **R14-c:** Given a refund request is refused by `check_refund`, when the same request is sent to `issue_refund`, then it is refused there too, no refund is recorded and no refund number is used. For example, given today is `2026-12-21` and `QB-1002` fresh item `F-104` with reason `damaged` is refused by `check_refund` because it is day 2 (R11-b), when that refund is issued, then it is refused and the next valid refund still gets `RF-0001`.

### Tickets and store isolation

- **R15-a:** Given `QB-1001` exists, when a ticket is created with summary `Where is my order?`, category `order_status`, priority `normal` and order `QB-1001`, then it succeeds with `T-0001`.
- **R15-b:** Given `QB-9999` does not exist, when a ticket is created with that order ID, then it is refused.
- **R15-c:** Given `QB-1001` exists, when a ticket is created with an empty summary or a 201-character summary, then it is refused.

- **R16-a:** Given `QB-1001` exists, when a ticket is created with category `refund` and priority `high`, then it is accepted.
- **R16-b:** Given `QB-1001` exists, when a ticket is created with category `payment` or priority `critical`, then it is refused.
- **R16-c:** Given `QB-1001` exists, when a ticket is created with category `REFUND` and priority `High`, then it is accepted as category `refund` and priority `high`.

- **R17-a:** Given two tickets are created in order for `QB-1001` and `QB-1002`, when both succeed, then their numbers are `T-0001` and `T-0002`.

- **R18-a:** Given two new stores A and B, when both start, then both have no tickets and no refunds. When A creates a ticket for `QB-1001`, A gets `T-0001` and B still has none. When B creates its first ticket, B also gets `T-0001`.
- **R18-b:** Given store A issues a valid refund for `QB-1001` item `F-102`, then A has `RF-0001` and store B still has no refunds.

## 5. Edge cases
- An empty or whitespace-only product search returns nothing.
- An unknown or malformed order ID returns no order.
- An already-refunded item line is refused and does not use a new refund number.
- Any request that `check_refund` refuses is also refused by `issue_refund`, with no refund recorded and no refund number used.
- A 200-character ticket summary is accepted; a 201-character summary is refused. A whitespace-only summary is refused as empty.
- An order that is `placed`, `packed` or `out_for_delivery` cannot receive a refund because R7 allows refunds only after delivery. If the customer changes their mind before delivery, that is a cancellation request, not a refund. A `cancelled` order also cannot receive a refund because it was never delivered.
- An invalid reason, category, priority or ticket order ID is refused.
- Phone, CNIC, email and card variants are masked; order IDs, prices and ordinary words stay unchanged.
- A delivery note with no personal data stays unchanged. A note that looks like an instruction remains data; Feature 3 handles that security rule.
- Day 1 and day 7 are accepted at their category limits; day 2 for fresh and day 8 for other categories are refused.
- The delivery fee is never refunded. A refund includes only the item's quantity × price.
- Two stores never share tickets or refunds.

## 6. Not included
- AI chat, tool calling, logs and guardrails; these belong to Features 2 and 3.
- Real payments, SMS or WhatsApp connections.
- Saving tickets or refunds after the program closes.
- Document search or RAG.
- Ticket triage bonus.
- Changes to the supplied data files.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Should a whitespace-only product search count as empty? | Yes. A search with only spaces has no name or SKU to match, so it returns nothing. |
| Should a whitespace-only ticket summary count as empty? | Yes. A summary with only spaces has no useful content, so it is refused as empty. |
| Are ticket categories and priorities case-sensitive? | No. Ticket categories and priorities are not case-sensitive. |

## 8. Change log
- v1 (2026-12-21): first version.
- v2 (2026-12-21): restored R12 so the delivery fee is never refunded; updated R7-a, R12-a, R13-a and the edge cases.
- v3 (2026-12-21): added R14-c so a refund refused by `check_refund` is also refused by `issue_refund` without using a refund number; added the matching edge case.

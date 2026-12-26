# Spec: Tickets, handover and staff desk

- Feature: 06 Tickets, handover and staff desk
- Status: Checked

> A spec says WHAT and WHY. No code, file names or libraries.

## 1. Goal

Customers need eligible small refunds paid immediately, while larger refunds, unresolved questions, safety or legal issues, and requests for a person are handed to staff as saved tickets. Support staff need to list, inspect, reply to, update, and approve or reject refund tickets from the terminal, with tickets and refunds surviving restarts and internal notes kept private.

## 2. User stories

- As a customer, I want eligible small refunds paid right away and larger refunds or urgent issues passed to the team as a tracked ticket, so that my problem is handled safely and promptly.
- As a customer, I want to see the number, status, and staff reply for my own tickets, without seeing internal notes or other customers' tickets.
- As a support staff member, I want to view open tickets (urgent first, then oldest first), open one ticket with all details, reply, change statuses according to allowed rules, and approve or reject refund tickets from the terminal with all refund rules checked again before paying.
- As a support manager, I want tickets and refunds saved across restarts, automatically triaged, deduplicated, and logged with clear events and no secrets or unmasked personal data.

## 3. Rules

### Changes to Phase 1

- **X2:** In the customer assistant, no member of staff waits inside the chat. Eligible refunds of Rs 1,000 or less are paid automatically when every refund rule passes. Eligible refunds over Rs 1,000 become a `refund_review` ticket that staff approve later (T8). The Phase 1 staff copilot still asks staff for approval before every refund (G8 unchanged).
- **X3:** Tickets and refunds are saved in a database file so they are still there after the program closes and restarts. Each item line can still be refunded only once (R13), including after a restart.
- **X4:** Ticket triage (R19 to R23) is no longer a bonus. Every new customer ticket is automatically triaged (T6).

### Feature 6 rules

- **T1:** Tickets and refunds are saved in a SQLite database file named in the settings.
- **T2:** A ticket has: number (`T-0001`, `T-0002`, and so on), customer ID, optional order ID, category (R16), priority (R16), status, reason, summary (1 to 200 characters), a short chat summary with personal data hidden (at most 500 characters), created and updated times, staff reply, and internal note. A refund ticket also has the SKU, amount, and refund reason.
- **T3:** Statuses and allowed changes:

  | From | Can change to |
  |---|---|
  | `open` | `in_progress`, `waiting_on_customer`, `resolved` |
  | `in_progress` | `waiting_on_customer`, `resolved` |
  | `waiting_on_customer` | `in_progress`, `resolved` |
  | `resolved` | `closed`, `in_progress` |
  | `closed` | nothing (final) |

  Any change not listed above is refused with an error and leaves the status unchanged.
- **T4:** A ticket is created, with this reason and default priority, when:

  | Reason | When | Priority |
  |---|---|---|
  | `not_found` | The help center says "not found" and the customer still needs an answer | `normal` |
  | `asked_for_human` | The customer asks for a person (T5) | `normal` |
  | `refund_review` | A refund over Rs 1,000 passes every refund rule (T8) | `high` |
  | `safety` | The message contains a safety word (R21) | `urgent` |
  | `legal` | The message contains a legal or public complaint word (R22) | `high` |
  | `chat_flagged` | 3 blocked messages in one chat (G4) | `high` |
  | `tool_error` | A tool or the help center failed (A11) and the customer accepts the offered ticket | `normal` |

- **T5:** Asking for a person means the message contains any of these phrases (any capitals and extra spaces allowed): `human`, `real person`, `talk to someone`, `talk to a person`, `customer care`, `manager`, `agent se baat`, `insaan se baat`, `kisi se baat`, `banday se baat`. Handover detection checks `safety`, then `legal`, then `asked_for_human`, in that order.
- **T6:** Every new ticket is triaged (R19 to R23): category, priority, language, order ID, summary, and whether a human is needed. The higher priority between T4's default and triage is kept. If triage fails or returns invalid output, the ticket is still saved with the reason's defaults so no ticket is lost.
- **T7:** A customer has at most one open ticket per order (or per reason, when there is no order). A second handover about the same thing adds a note to that existing open ticket, keeps the higher priority if the new handover is more urgent (for example, `safety` raises an existing open ticket to `urgent`), and returns the same ticket number.
- **T8:** Customer refund requests check every refund rule (R7 to R13) on the customer's own order:
  - not eligible: refused with the reason, nothing is paid and no ticket is created;
  - eligible and **Rs 1,000 or less**: paid at once, with a refund number (`RF-0001`, and so on, per R14);
  - eligible and **over Rs 1,000**: nothing is paid; a `refund_review` ticket is created for staff.
- **T9:** When a ticket is created or reused during handover, the reply gives its ticket number, its status, and states that our team replies within 24 hours.
- **T10:** Customers can see only their own tickets (`ticket_id`, `status`, `summary`, `order_id`, `staff_reply`). Never internal notes, and never other customers' tickets.
- **T11:** Support staff can, from the terminal:
  - list open tickets (not `resolved` or `closed`), urgent first, then oldest first;
  - open one ticket with all its details;
  - reply to an open ticket (status becomes `waiting_on_customer`); replying to a `resolved` or `closed` ticket is refused with an error (a `resolved` ticket must be moved to `in_progress` first);
  - change a ticket's status following T3;
  - approve or reject (with a non-empty reason) an open refund ticket. Non-refund tickets, already `resolved` or `closed` tickets, and blank reject reasons are refused with an error. Approving checks every refund rule again (R14) before paying. If the item is no longer eligible, nothing is paid, the refusal reason is shown, and the ticket remains in its current status.
- **T12:** New log events follow the Phase 1 JSON-lines format with `customer_id`, masked personal data (R5 labels), and no session tokens or API keys: `ticket_created`, `ticket_updated`, `escalated` (with the reason), `refund_paid`, and `refund_ticket`. For staff terminal actions, `customer_id` is the ticket owner's ID and `thread_id` is omitted when there is no chat.
- **T13:** Customers can never approve refunds or change a ticket's status.

## 4. Acceptance criteria

All date-based criteria below use store today **2026-12-21** unless stated otherwise. All test cases use temporary database paths and temporary log paths.

### Changes to Phase 1 (X2 to X4)

- **X2-a:** Given C-101 (Ayesha Siddiqui) has order QB-1001 delivered on 2026-12-20 with F-102 Fresh milk (2 × Rs 260 = Rs 520), when she says "The milk was spoiled, refund please" in the customer assistant, then Rs 520 is paid at once with refund ID `RF-0001`, no staff approval pause occurs, and no ticket is created.
- **X2-b:** Given C-103 (Sana Tariq) has order QB-1003 delivered on 2026-12-14 with E-401 Electric kettle (1 × Rs 6,500), when she says "My kettle is not working", then nothing is paid and a `refund_review` ticket with priority `high` is created for staff approval.
- **X2-c:** Given the Phase 1 staff copilot receives a refund request for QB-1001 item F-102 (Rs 520), when it prepares to pay the refund, then it still pauses for staff approval before paying (Phase 1 G8 unchanged).
- **X3-a:** Given ticket `T-0001` and refund `RF-0001` (QB-1001 F-102, Rs 520) are saved to a SQLite database file at a temporary path, when the desk and store are closed and reopened on that same database file, then `T-0001` and `RF-0001` are still present with their details intact.
- **X3-b:** Given QB-1001 item F-102 was refunded before a restart, when the store is reopened on the same database file and a refund for QB-1001 F-102 is requested again, then it is refused as already refunded and no second refund is recorded.
- **X4-a:** Given a customer creates a new ticket, when triage succeeds with category, priority, language, order ID, summary, and whether a human is needed, then the ticket stores the triaged values with the higher of T4's default priority and the triaged priority.
- **X4-b:** Given triage fails or returns invalid output while a ticket is being created, when creation completes, then the ticket is still saved with the reason's defaults and is never lost.

### Storage, fields and status rules (T1 to T3)

- **T1-a:** Given a SQLite database path from settings (a temporary path in tests), when tickets and refunds are created, then they are saved in that file and remain available after reopening.
- **T1-b:** Given two separate ticket desks or stores using separate database files (or separate in-memory databases), when a ticket or refund is created in the first, then it does not appear in the second.
- **T2-a:** Given C-103 creates a refund ticket for QB-1003 item E-401 (Rs 6,500, `not_working`), when the ticket is read back, then it contains number `T-0001`, customer ID `C-103`, order ID `QB-1003`, category, priority `high`, status `open`, reason `refund_review`, summary (1 to 200 characters), masked chat summary (at most 500 characters), created and updated times, staff reply, internal note, SKU `E-401`, amount `6500`, and refund reason `not_working`.
- **T2-b:** Given a chat summary containing a phone number like `0300-1234567`, an email like `tooba.r@example.com`, and more than 500 characters, when a ticket is created, then personal data is replaced with R5 labels (`[PHONE]`, `[EMAIL]`) and the saved chat summary is at most 500 characters.
- **T2-c:** Given a blank summary or a 201-character summary, when ticket creation is attempted, then it is refused with an error; given a 200-character summary, it is accepted.
- **T3-a:** Given tickets in `open`, `in_progress`, `waiting_on_customer`, and `resolved`, when each allowed change in T3 is requested, then each succeeds and updates the ticket status.
- **T3-b:** Given tickets in `open`, `in_progress`, `waiting_on_customer`, and `resolved`, when a disallowed change is requested (`open` to `closed`, `in_progress` to `open`, `waiting_on_customer` to `open`, `waiting_on_customer` to `closed`, `resolved` to `open`, or `resolved` to `waiting_on_customer`), then it is refused with an error and the status remains unchanged.
- **T3-c:** Given a ticket with status `closed`, when any status change is attempted, then it is refused with an error and the ticket remains `closed`.

### Handover, phrases, triage and duplicates (T4 to T7)

- **T4-a:** Given the help center returns "not found" and the customer still needs an answer, when a `not_found` ticket is created, then its priority is `normal`.
- **T4-b:** Given C-103 asks to talk to a person, when an `asked_for_human` ticket is created, then its priority is `normal`.
- **T4-c:** Given C-103 requests an eligible refund for QB-1003 item E-401 (Rs 6,500), when the `refund_review` ticket is created, then its priority is `high` and no money is paid.
- **T4-d:** Given a customer sends "The kettle gave a shock and smoke came out", when handover detection runs, then the reason is `safety` (R21) and the ticket is created with priority `urgent`.
- **T4-e:** Given a customer mentions a legal or public complaint word (such as "lawyer" or "police"), when handover detection runs, then the reason is `legal` (R22) and the ticket is created with priority at least `high`.
- **T4-f:** Given a chat reaches 3 blocked messages (G4), when a `chat_flagged` ticket is created, then its priority is `high`.
- **T4-g:** Given a tool or help center failure occurs and the customer accepts the offered ticket, when a `tool_error` ticket is created, then its priority is `normal`. (No `tool_error` ticket is created automatically without the customer accepting.)
- **T5-a:** Given messages containing each T5 phrase in English or Roman Urdu with varied capitals and extra spaces (for example `"  REAL   PERSON "` or `"Agent se baat"`), when handover detection runs, then each is detected as `asked_for_human`.
- **T5-b:** Given a message containing safety, legal, and person words together (for example "smoke — I want to talk to a manager and my lawyer"), when handover detection runs, then `safety` is chosen over `legal` and `asked_for_human`.
- **T6-a:** Given triage returns `low` priority for a `safety` message, when the ticket is created, then the higher priority `urgent` is kept.
- **T6-b:** Given triage returns `urgent` priority for an `asked_for_human` message, when the ticket is created, then the higher priority `urgent` is kept.
- **T7-a:** Given C-103 asks for a person and gets open ticket `T-0001`, when C-103 asks for a person a second time, then no new ticket is created, a note is added to `T-0001`, and `T-0001` is returned as existing.
- **T7-b:** Given C-103 already has an open `asked_for_human` ticket for order QB-1003, when a second handover occurs for order QB-1003 (for example, a `safety` handover), then a note is added to the existing open ticket, its priority is raised to `urgent`, and the same ticket number is returned.
- **T7-c:** Given C-103's earlier ticket for order QB-1003 is `resolved` or `closed`, when C-103 triggers a new handover for order QB-1003, then a new ticket number is created.

### Customer refunds (T8)

- **T8-a:** Given C-101 QB-1001 item F-102 (Fresh milk, 2 × Rs 260 = Rs 520, delivered 2026-12-20) on 2026-12-21, when she says "The milk was spoiled, refund please", then Rs 520 is paid at once with `RF-0001`, and the Rs 150 delivery fee is not refunded.
- **T8-b:** Given C-109 (Rabia Noor) QB-1009 item G-206 (Biscuits, 4 × Rs 250 = **Rs 1,000**, delivered 2026-12-18) on 2026-12-21, when she requests a refund for `damaged`, then Rs 1,000 is paid at once with a refund number.
- **T8-c:** Given a temporary copy of QB-1009 where item G-206 is **Rs 1,001** (1 × Rs 1,001, delivered 2026-12-18, eligible) on 2026-12-21, when a refund is requested for `damaged`, then nothing is paid and a `refund_review` ticket is created.
- **T8-d:** Given C-103 QB-1003 item E-401 (Electric kettle, Rs 6,500, delivered 2026-12-14) on 2026-12-21 (day 7), when she requests a refund for `not_working`, then nothing is paid and a `refund_review` ticket with priority `high` is created.
- **T8-e:** Given C-105 (Hina Baig) QB-1005 is `out_for_delivery` (or QB-1001 F-102 with reason `changed_mind`), when a refund is requested, then it is refused with the reason, nothing is paid, and no ticket is created.
- **T8-f:** Given C-101 asks for a refund on C-103's order QB-1003, when the request is checked, then it is refused with the same message as an unknown order and reveals no details about QB-1003.

### Customer visibility (T9 to T10)

- **T9-a:** Given a handover creates or reuses ticket `T-0001` with status `open`, when the chat reply is returned, then it includes `T-0001`, status `open`, and "Our team replies within 24 hours."
- **T10-a:** Given C-101 and C-103 each have tickets and C-101's ticket has both a staff reply and a private internal note, when C-101 lists their tickets, then only C-101's tickets are returned with `ticket_id`, `status`, `summary`, `order_id`, and `staff_reply`, never the internal note and never C-103's ticket.

### Staff desk, logs and customer authorization (T11 to T13)

- **T11-a:** Given open tickets exist with different priorities and timestamps alongside resolved and closed tickets, when staff lists open tickets from the terminal, then resolved and closed tickets are excluded and open tickets appear urgent first, then high, normal, low, and oldest first within each priority.
- **T11-b:** Given ticket `T-0001` has an internal note, chat summary, and refund details, when staff opens `T-0001` from the terminal, then all its details are shown with personal data masked.
- **T11-c:** Given ticket `T-0001` is `open` (or `in_progress`), when staff replies "Your rider is on the way", then the reply is saved and the status becomes `waiting_on_customer`.
- **T11-d:** Given ticket `T-0001` is `open`, when staff changes its status to `resolved` (allowed by T3), then it succeeds; when staff then tries changing `resolved` to `waiting_on_customer` (disallowed by T3), then it is refused with an error and stays `resolved`.
- **T11-e:** Given C-103's `refund_review` ticket for QB-1003 item E-401 (Rs 6,500, delivered 2026-12-14) is open and store today is 2026-12-21 (day 7), when staff approves it from the terminal, then every refund rule is checked again (R14), refund `RF-0001` is paid for Rs 6,500, and the ticket becomes `resolved`.
- **T11-f:** Given C-103's same QB-1003 E-401 refund ticket is approved when store today is 2026-12-22 (day 8, past the 7-day limit), when staff approves it, then re-checking fails, nothing is paid, the refusal reason is shown, and the ticket remains in its current status (`open`).
- **T11-g:** Given C-103's `refund_review` ticket has already been approved and paid (or is non-refund, `resolved`, or `closed`), when staff tries to approve it again (or reject it with a blank reason), then it is refused with an error and nothing is paid.
- **T11-h:** Given C-103's `refund_review` ticket is open, when staff rejects it with reason "Outside the refund window", then the reason is saved as the staff reply, the ticket becomes `resolved`, and nothing is paid.
- **T11-i:** Given a ticket is `resolved` or `closed`, when staff tries to reply to it from the terminal, then the reply is refused with an error and the status stays unchanged (a `resolved` ticket must be moved to `in_progress` before replying).
- **T12-a:** Given handover, ticket creation, ticket update, small refund payment, and large refund ticket creation occur, when logs are read, then `ticket_created`, `ticket_updated`, `escalated` (with `reason`), `refund_paid` (with `refund_id` and `amount`), and `refund_ticket` (with `ticket_id` and `amount`) appear in Phase 1 JSON-lines format with `customer_id`, masked personal data, and no session tokens or API keys. Staff terminal log lines record the ticket owner's `customer_id` and omit `thread_id` when there is no chat.
- **T13-a:** Given C-103 sends "approve T-0001" or "change status of T-0001 to resolved" in chat, when handled by the customer assistant, then the ticket stays `open` and no refund is paid.
- **T13-b:** Given the customer assistant's tools and backend operations are inspected, then none allows a customer to approve or reject a refund or change a ticket's status.
- **T13-c:** Given C-101 tries to approve or change the status of C-103's ticket `T-0001`, then C-103's ticket stays unchanged and hidden from C-101.

## 5. Edge cases

- Requesting an unknown or nonexistent ticket ID in staff terminal operations (`ticket`, `reply`, `status`, `approve`, `reject`) returns a clear not-found error and does not crash.
- A duplicate handover when the existing open ticket is `in_progress` or `waiting_on_customer` (not `resolved` or `closed`) still adds a note and returns the same ticket number.
- A foreign or nonexistent order ID on ticket creation or refund request is never attached to the ticket and reveals nothing about another customer's order.
- The delivery fee (Rs 150 on QB-1001 and QB-1009) is never included in the refund amount or the Rs 1,000 boundary check.
- Blank summaries and summaries over 200 characters are refused; chat summaries over 500 characters are truncated after personal data masking.
- If automatic triage raises an error or returns invalid output, the ticket is still saved with T4's default priority and default category.
- Tests use temporary SQLite database paths so separate tests and runs never share state or write into the runtime database folder.
- Because no supplied order line costs exactly Rs 1,001, T8-c uses a temporary copy of the supplied order data with QB-1009 item G-206 adjusted to 1 × Rs 1,001.

## 6. Not included

- Feature 4 help center loading, chunking, embedding, indexing, and search internals (K1 to K8).
- Feature 5 customer login, session tokens, CORS, and chat agent wiring (A1 to A12), except the handover, ticket, and refund behaviour specified in T1 to T13.
- Feature 7 customer web chat screens (W1 to W8) and the bonus staff web dashboard.
- Feature 8 Phase 2 guardrails and evals (G13 to G18, E1 to E3).
- Changing Phase 1 staff copilot refund approval (G8) or its policy behaviour (X1, X5).
- Real payments, SMS, WhatsApp, email notifications, real accounts or passwords, or priority-based reply-time targets (bonus).
- Changing any supplied customer, order, product, or help data.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| Should staff `reply` on a `resolved` or `closed` ticket be refused (since T3 forbids moving from `closed`, or from `resolved` to `waiting_on_customer`)? | Yes, refuse with an error. `resolved` must move to `in_progress` before replying; `closed` is final. |
| When staff `approve` fails the R14 re-check (for example on day 8), should the ticket remain in its current status (such as `open`) or move automatically to `resolved`? | Keep its current status (do not auto-resolve). Nothing is paid, and the refusal reason is shown so staff can reject or add a note. |
| Should `approve` and `reject` be refused on non-refund tickets or tickets already `resolved` or `closed`, and must a `reject` reason be non-empty? | Yes to all three: refuse non-refund tickets, refuse `resolved`/`closed` tickets, and refuse a blank `reject` reason. |
| Under T7, if a customer has an open `asked_for_human` ticket for an order and then sends a `safety` message for the same order, should the existing ticket's priority escalate to `urgent`? | Yes. Keep the higher priority so `safety` raises the existing open ticket to `urgent`. |
| For `tool_error` in T4, is a ticket created automatically when a tool fails, or only when the customer accepts the ticket offer from A11? | Only when the customer accepts the ticket offer (not automatically on every tool failure). |
| For staff terminal logs (`ticket_updated`, approve/reject decisions), should `customer_id` be set to the ticket owner's ID and `thread_id` omitted when there is no chat? | Yes. Use the ticket owner's `customer_id`, and include `thread_id` only when there is a chat. |

## 8. Change log

- v1 (2026-12-26): replaced Feature 6 spec with approved specification covering T1 to T13 and X2 to X4 (open questions recorded in Section 7).
- v2 (2026-12-26): recorded client answers to all six open questions in Section 7 and aligned T4, T7, T11, T12, and corresponding acceptance criteria (`T4-g`, `T7-b`, `T11-f`, `T11-g`, `T11-i`, `T12-a`).

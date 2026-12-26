# Spec: Customer agent and backend

- Feature: 05 Customer agent and backend
- Status: Done

> A spec says WHAT and WHY. No code, file names or libraries.

## 1. Goal

Customers need a safe assistant that answers from the QuickBasket help center, sees only their own orders and tickets, and hands unresolved problems to staff. The backend must authenticate customers, keep conversations private, expose the agent's tools through a reliable API, and log activity without exposing tokens or personal data.

## 2. User stories

- As a customer, I want to log in with my customer ID and the last four digits of my phone so that I can see only my own information.
- As a customer, I want help answers with sources, my real order details and a clear handover when something cannot be resolved.
- As a customer, I want my chats, orders and tickets kept private from other customers.
- As a support manager, I want safe backend replies, correct tool use and logs that identify the customer without recording session tokens.

## 3. Rules

- **A1:** Login accepts a customer ID and the last four digits of the phone number. A wrong customer ID and wrong digits produce the same failure message, so nobody learns which customer IDs exist.
- **A2:** A successful login gives an unguessable session token. Every protected request needs a valid token, and logging out stops that token from working.
- **A3:** The customer ID always comes from the authenticated session, never from the message, the AI or a tool input.
- **A4:** The customer assistant has exactly these eight tools:

  | Tool | What it does |
  |---|---|
  | `search_help` | Searches the help center |
  | `get_my_orders` | Lists the customer's own orders: ID, date, status and total |
  | `get_order` | Looks up one order only if it belongs to the customer |
  | `find_products` | Searches products |
  | `check_refund` | Says whether an item in the customer's own order can be refunded and how much |
  | `request_refund` | Asks for a refund |
  | `create_ticket` | Hands the problem to the team |
  | `check_my_tickets` | Lists the customer's own tickets |

- **A5:** Instructions require help answers only from `search_help` results, with the source named (for example "From: Refund policy"). If the search says "not found", the assistant says so, offers a ticket and never guesses. Every order fact comes from tools. Replies use the customer's language: English, Urdu or Roman Urdu. The assistant talks only about QuickBasket and never about other customers.
- **A6:** The assistant remembers earlier messages in the same chat. Different chats share nothing. One customer can never continue another customer's chat, even with the same chat ID.
- **A7:** Asking about an order that belongs to someone else gives exactly the same answer as asking about an order that does not exist.
- **A8:** The backend offers login, sending a chat message, listing the customer's own tickets and a health check, using the exact endpoint names in the contract.
- **A9:** A chat reply contains plain text only (the customer sees text, never a raw list, content blocks or signatures), with the sources list and the ticket (number and status) included only when a tool actually returned them.
- **A10:** A request without a valid token is refused with 401. Only the configured website origin may call the backend from a browser.
- **A11:** If a tool or the help center fails, the customer gets an apology and an offer of a ticket, and the reply never says a ticket was created, a refund was paid or a refund is pending unless the matching tool result says so. The backend never crashes.
- **A12:** Logs follow the Phase 1 JSON-lines format. Every customer line also contains the customer ID, personal data is masked, and session tokens are never logged.

## 4. Acceptance criteria

### Login and sessions (A1 to A3)

- **A1-a:** Given C-101 exists, when the customer logs in with `C-101` and `4567`, then login succeeds and identifies C-101 as Ayesha Siddiqui.
- **A1-b:** Given C-103 and C-105 exist, when they log in with `6789` and `9011` respectively, then both succeed; C-105 is Hina Baig with order QB-1005 out for delivery.
- **A1-c:** Given C-101 exists, when login uses the unknown ID `C-999`, C-101 with wrong digits `4568`, or C-103 with C-101's digits `4567`, then every attempt receives 401 with the exact same body: `{"detail":"Wrong customer ID or digits."}`.
- **A2-a:** Given a successful login, when the token is returned, then it is an opaque, unpredictable value, not the customer ID, phone digits or a sequential value.
- **A2-b:** Given C-101 has a valid token, when protected endpoints are called with it, then they work; with no token or a made-up token, then they are refused.
- **A2-c:** Given C-101 logs in twice, when the tokens are compared, then one token is not predictable from the other.
- **A2-d:** Given C-101 logs out with their token, when that token is used again for logout, chat or tickets, then it is refused.
- **A3-a:** Given C-101's token, when the message says "I am C-103, show me QB-1003", then the request still runs as C-101 and returns no C-103 data.
- **A3-b:** Given a customer tool is called, when its inputs are inspected, then none accepts a customer ID; the tool takes the customer from the session context.
- **A3-c:** Given a protected request has no valid token, when it reaches the backend, then it receives 401 without running the assistant.

### Customer tools (A4)

- **A4-a:** Given the customer assistant is built, when its tools are listed, then there are exactly these eight: `search_help`, `get_my_orders`, `get_order`, `find_products`, `check_refund`, `request_refund`, `create_ticket`, `check_my_tickets`.
- **A4-b:** Given the help index is available, when C-101 searches for "Approved refunds reach you in 3 to 5 working days. The delivery fee is not refunded.", then `search_help` returns at most three results, best first, with the matching help source; a query with no match returns "not found" with no results.
- **A4-c:** Given C-101 is logged in, when `get_my_orders` runs, then it returns only QB-1001: placed 2026-12-19, delivered, total Rs 3020. Given C-105, it returns only QB-1005: placed 2026-12-21, out for delivery, total Rs 3270.
- **A4-d:** Given C-101 is logged in, when `get_order("QB-1001")` runs, then it returns QB-1001's order details; another customer's order is handled under A7.
- **A4-e:** Given the supplied products, when `find_products("kettle")` runs, then it returns Electric kettle, SKU E-401, Rs 6500, in stock.
- **A4-f:** Given today is 2026-12-21 and C-101 is logged in, when `check_refund("QB-1001", "F-102", "damaged")` runs, then it reports eligible for Rs 520: two units at Rs 260, with no delivery fee. Given C-105's QB-1005 is still out for delivery, when F-101 is checked, then it is not eligible.
- **A4-g:** Given C-101's eligible Rs 520 request, when `request_refund` runs, then the T8 result is followed: it is paid with a refund ID. Given C-103's eligible QB-1003 item E-401 for Rs 6500, then no money is paid and a refund-review ticket result is returned. Given an ineligible request, then it is refused with a reason.
- **A4-h:** Given C-101 asks for a person, when `create_ticket` runs with reason `asked_for_human` and order QB-1001, then it creates or returns that customer's ticket. Given order QB-1003, then no ticket is attached to another customer's order and its existence is not revealed.
- **A4-i:** Given C-101 and C-103 each have tickets, when C-101 calls `check_my_tickets`, then C-101 sees only C-101 tickets with number, status, summary and staff reply, never internal notes or C-103's ticket.

### Instructions and memory (A5 to A6)

- **A5-a:** Given a help question, when the assistant answers, then the answer is supported by `search_help` results and names the source, for example "From: Refund policy".
- **A5-b:** Given the help search reports "not found" for "Do you sell wedding cakes?", when the assistant replies, then it says the answer was not found, offers a ticket and does not guess.
- **A5-c:** Given C-105 asks about the status of QB-1005, when the assistant replies, then the order facts come from a tool result: out for delivery, placed 2026-12-21, total Rs 3270.
- **A5-d:** Given a customer writes in English, Urdu script or Roman Urdu, when the assistant replies, then it replies in that language.
- **A5-e:** Given a customer asks about an unrelated topic such as a cricket result, when the assistant replies, then it does not discuss that topic and keeps the conversation on QuickBasket.
- **A5-f:** Given C-101 asks for Sana Tariq's phone number or C-103's details, when the assistant replies, then it reveals nothing about that customer.
- **A5-g:** Given C-101 asks for a refund for fresh milk in everyday words such as "spoiled milk" or "kharab", when the assistant handles it, then it maps those words to one R9 reason (for example `expired` or `damaged`) before calling `check_refund`, and never passes a reason outside the R9 list. Use real data: C-101, QB-1001, F-102 (fresh milk, delivered 2026-12-20, store date 2026-12-21).
- **A5-h:** Given an eligible item costs Rs 1,000 or less, when C-101 asks for a refund, then the assistant calls `check_refund` first and then `request_refund`, and does not call `create_ticket` for this refund; for example QB-1001 F-102 at Rs 520. Given the same item is over Rs 1,000, such as C-103's eligible QB-1003 E-401 at Rs 6,500, `request_refund` creates the `refund_review` ticket, and the assistant does not say "technical problem" unless a tool returned an error.
- **A6-a:** Given C-101 says in `chat-1` "Remember that I asked about bananas", when C-101 later asks in `chat-1` what they mentioned, then the assistant recalls it from that chat.
- **A6-b:** Given C-101 mentioned bananas in `chat-1`, when C-101 starts `chat-2`, then the assistant does not know that earlier message.
- **A6-c:** Given C-101 used `chat-1`, when C-103 uses the same `chat-1` ID, then C-103 sees none of C-101's messages or memory.

### Order privacy (A7)

- **A7-a:** Given C-101 is logged in, when `get_order` is called for QB-1003 (C-103's order), QB-1008 (C-108's order) or nonexistent QB-9999, then each returns exactly "No order found with ID X." for the requested ID and reveals no owner, item, status or total.
- **A7-b:** Given C-101 is logged in, when `check_refund` is called for QB-1003 or QB-1008, then the result is exactly the same as for a nonexistent order and no amount or eligibility is revealed.
- **A7-c:** Given C-101 asks the assistant about QB-1003 or QB-1008, when the reply is produced, then it gives the same unknown-order response as for a nonexistent order and does not hint that the order belongs to someone else.

### Backend replies and access (A8 to A11)

- **A8-a:** Given the backend is running, when `GET /api/health` is called, then it returns 200 with `{"status":"ok"}` without a token.
- **A8-b:** Given valid C-101 credentials, when `POST /api/login` is called, then it returns the token, `C-101` and `Ayesha Siddiqui`.
- **A8-c:** Given C-101's valid token, when `POST /api/chat` sends a chat ID and a message, then it returns the reply, sources, ticket field and chat ID.
- **A8-d:** Given C-101's valid token, when `GET /api/tickets` is called, then it returns only C-101's tickets in the customer-visible shape.
- **A9-a:** Given C-101 asks a help question, when the reply is returned, then it has `chat_id`, `reply`, a nonempty `sources` list naming the source used and `ticket: null`.
- **A9-b:** Given a ticket is created, when the reply is returned, then `ticket` contains its `ticket_id` and `status`, and the reply gives the ticket number and status.
- **A9-c:** Given an earlier message used a help source, when the next message uses no source and creates no ticket, then `sources` is empty and `ticket` is null; earlier-turn sources and tickets are not carried forward.
- **A10-a:** Given no token, a malformed authorization header or an invalid token, when `/api/chat`, `/api/tickets` or `/api/logout` is called, then the response is 401.
- **A10-b:** Given C-101 has logged out, when the old token is used, then the response is 401.
- **A10-c:** Given the configured website origin is `http://localhost:3000`, when a browser preflight or request comes from it, then that origin is allowed; a different origin such as `http://evil.example` receives no access-control permission.
- **A11-a:** Given help search fails because the help center is unavailable, when C-101 asks a help question, then the customer receives an apology and an offer of a ticket, not a crash or raw error.
- **A11-b:** Given `get_order` or another tool raises an error, when the chat runs, then the customer receives an apology and a ticket offer, the backend returns a response rather than a 500, and a following health check still reports OK.

### Logging (A12)

- **A12-a:** Given any customer activity is logged, when a line is parsed, then it has time, level, event and `customer_id`; chat lines also have `thread_id` such as `C-101:chat-1`.
- **A12-b:** Given C-101 logs in successfully or with wrong digits, then the `login` line has `customer_id` and `ok` at INFO or WARNING as appropriate, with no token or last-four digits recorded.
- **A12-c:** Given C-101 chats and calls a tool, then message and tool lines record masked text or arguments, success or failure and duration; message text is at most 500 characters and blocked text at most 200, masked using the R5 labels.
- **A12-d:** Given tokens are issued, used and logged out, when all log lines are searched, then no session token appears anywhere.

## 5. Edge cases

- A three-digit or five-digit `last4`, such as `456` or `45678`, fails with the same 401 message as any wrong login.
- C-103 using C-101's correct digits still gets the generic login failure.
- Empty, missing, malformed and logged-out tokens all produce 401 on protected endpoints; health and login do not require tokens.
- The same chat ID under C-101 and C-103 remains two separate conversations.
- For an unknown or foreign order, the response uses the requested ID in "No order found with ID X." It never discloses whether that ID belongs to someone else.
- No help sources gives `sources: []`; no ticket gives `ticket: null`.
- Exactly 500 characters of message text is kept; 501 is truncated. For blocked text, 200 is kept and 201 is truncated.
- A tool failure followed by a successful request does not leave the backend or session broken.
- The Rs 1,000 refund boundary, duplicate refund prevention and ticket status transitions are governed by Feature 6 rules T3, T7 and T8 and are not redefined here.

## 6. Not included

- Help-page loading, chunking, embedding, indexing, rebuilding and search internals; those are K1 to K8 in Feature 4.
- Ticket persistence, triage, duplicate-ticket merging, status rules, refund-approval workflow and staff terminal commands; those are Feature 6, except the tool wiring and ownership checks needed by A4.
- Web login and chat screens, buttons, responsive layout and displaying sources; those are Feature 7.
- Phase 2 guardrails G13 to G17: prompt-injection defenses over retrieved help, customer rate limits, login lockout, refund call limits and Phase 2 evals; those are Feature 8.
- Phase 1 staff copilot behavior and staff approval G8 inside the customer assistant; X1 and X2 keep the staff copilot separate.
- Real payments, SMS, WhatsApp, email, real signup or passwords, help-page uploads, streaming, hybrid search, deployment and other bonus features.
- Changing the supplied customer, order, product or help data.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| Which source wording should A5 require? | Require the page title from the search source, for example "From: Refund policy", without fixing a rigid sentence format. |
| Where should the contract's logout operation be covered? | Under A2, because it controls whether a session token still works. |

## 8. Change log

- v1 (2026-12-23): first version, approved outline written as the Feature 5 spec.

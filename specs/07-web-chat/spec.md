# Spec: Customer web chat

- Feature: 07 Customer web chat
- Status: Draft

> A spec says WHAT and WHY. No code, file names or libraries here.

## 1. Goal

Customers need a clean, mobile-friendly website chat to log in with their customer ID and phone's last four digits, message the QuickBasket assistant with clear loading feedback, see help sources and created ticket numbers and statuses, review their own tickets, hand off to a person, start a new chat, and log out, without exposing API keys or secrets in the browser.

## 2. User stories

- As a customer, I want to sign in with my customer ID and the last 4 digits of my phone so that I can safely access only my own chats and tickets.
- As a customer, I want to see when the assistant is typing, read answers with their help sources underneath, and see my ticket number and status right away when a ticket is created.
- As a customer, I want to view my tickets with status and staff replies, ask to talk to a person, start a new chat, and log out cleanly on a desktop or phone screen.
- As a support manager, I want the web chat to talk only to our backend and contain no API keys or secrets.

## 3. Rules

- **W1:** The login screen asks for customer ID and the last 4 digits of the phone number, and shows one clear failure message. The same message is shown for a wrong ID and wrong digits (A1).
- **W2:** The chat screen shows the conversation, a message box, and a Send button. While the assistant works, the Send button is disabled and `"typing…"` shows. Then the reply appears in the conversation.
- **W3:** Under each answer that uses help center results, the sources are shown.
- **W4:** When a ticket is created during chat, the chat displays its ticket number and status.
- **W5:** A `"My tickets"` view lists only the logged-in customer's own tickets with customer-visible fields (`ticket_id`, `status`, `summary`, `order_id`, `staff_reply`, per T10), never internal notes or other customers' tickets.
- **W6:** A `"Talk to a person"` button hands the chat to the team with reason `asked_for_human` (T4, T5).
- **W7:** A `"New chat"` button starts a fresh chat ID. A `"Log out"` button calls `/api/logout` and forgets the session token.
- **W8:** The web page contains no API keys or secrets (G18), talks only to our backend (with `FRONTEND_ORIGIN` configured when served separately), and works on a phone-sized screen.

## 4. Acceptance criteria

> Feature 7 web verification is a manual browser checklist in `specs/07-web-chat/tasks.md` (not pytest). Each criterion includes how it is verified in the browser.

### Login (W1)

- **W1-a:** Given C-101 (Ayesha Siddiqui, last 4 digits `4567`) opens the login screen, when she enters customer ID `C-101` and last 4 digits `4567` and submits, then login succeeds, she is identified as Ayesha Siddiqui, and the chat screen opens.
  - **How checked:** Browser UI + F12 Network tab (`POST /api/login` returns `200` with `token`, `customer_id: "C-101"`, `name: "Ayesha Siddiqui"`).

- **W1-b:** Given the login screen is open, when someone submits an unknown ID (`C-999` with `4567`), wrong digits (`C-101` with `4568`), or another customer's digits (`C-103` with `4567`), then the screen displays the exact same clear error message (`Wrong customer ID or digits.`) for all attempts without revealing whether the customer ID exists.
  - **How checked:** Browser UI + F12 Network tab (`POST /api/login` returns `401` with identical body `{"detail":"Wrong customer ID or digits."}` for each case).

### Chat loading and replies (W2)

- **W2-a:** Given C-101 is logged in on the chat screen, when she enters a message and sends it, then her message appears in the conversation, the Send button is disabled and `"typing…"` is visible while the assistant is working, and once the response arrives `"typing…"` disappears, the assistant's reply appears, and Send is enabled again.
  - **How checked:** Browser UI + F12 Network tab (observe `POST /api/chat` in-flight state: disabled Send button and `"typing…"` visible, then cleared when `200` completes).

### Sources (W3)

- **W3-a:** Given C-101 is in the chat screen, when she asks `"Can I pay with card?"`, then the reply appears with `"Payment methods › Card on delivery"` shown under that answer as its source; a later reply with no help sources shows no stale sources from earlier answers.
  - **How checked:** Browser UI + F12 Network tab (verify the `sources` array in the `POST /api/chat` response includes `"Payment methods › Card on delivery"` and it renders under that message only).

### Ticket display in chat (W4)

- **W4-a:** Given C-103 (Sana Tariq, last 4 digits `6789`) is logged in on the chat screen, when she sends `"My kettle is not working"` (for QB-1003 item E-401, Rs 6,500), then the chat displays the created refund ticket number `T-0001` and status `open`.
  - **How checked:** Browser UI + F12 Network tab (inspect `ticket: {"ticket_id": "T-0001", "status": "open"}` in the `POST /api/chat` response and confirm `T-0001` and `open` appear in the chat).

### My tickets (W5)

- **W5-a:** Given C-103 has ticket `T-0001` (with status `open` and any staff reply) and C-101 also has a ticket in the system, when C-103 opens `"My tickets"`, then only C-103's tickets are listed showing ticket number, status, summary, order ID (if any), and staff reply, never internal notes and never C-101's tickets.
  - **How checked:** Browser UI + F12 Network tab (`GET /api/tickets` response and rendered list show only C-103's tickets with customer-visible fields only).

### Talk to a person (W6)

- **W6-a:** Given C-101 is in the chat screen, when she clicks `"Talk to a person"`, then the chat triggers a handover to the team with reason `asked_for_human` (T4, T5) and displays the returned ticket number and status in the chat.
  - **How checked:** Browser UI + F12 Network tab (click `"Talk to a person"`, confirm `POST /api/chat` returns a `ticket` object with `ticket_id` and `status`, and verify both render in the chat).

### New chat and log out (W7)

- **W7-a:** Given C-101 has an active conversation in the chat screen, when she clicks `"New chat"` and sends a new message, then the old messages are cleared from the active chat view and a fresh `chat_id` is used so the new chat does not share the previous chat's conversation.
  - **How checked:** Browser UI + F12 Network tab (compare `chat_id` in `POST /api/chat` payload before and after clicking `"New chat"`, and confirm earlier messages do not carry over).

- **W7-b:** Given C-101 is logged in with an active session token, when she clicks `"Log out"`, then `/api/logout` is called, the browser forgets the session token, the screen returns to login, and the logged-out token is no longer accepted.
  - **How checked:** Browser UI + F12 Network tab and Application/Storage inspector (verify `POST /api/logout` returns `200`, the token is removed from browser state/storage, and the login screen appears).

### No secrets, backend-only, phone layout (W8)

- **W8-a:** Given the web chat is loaded and used for login, chat, and tickets, when the page source, loaded scripts, storage, and network requests are inspected, then no API keys or secrets (Gemini or Qdrant keys, G18) exist anywhere in the client, and every network call goes only to our configured backend (`/api/health`, `/api/login`, `/api/logout`, `/api/chat`, `/api/tickets`, allowed via `FRONTEND_ORIGIN` when cross-origin).
  - **How checked:** Browser F12 Sources / View Page Source (search for `GOOGLE_API_KEY`, `QDRANT_API_KEY`, `AIza`) + F12 Network tab (confirm only backend `/api/*` calls and no direct calls to Gemini or Qdrant).

- **W8-b:** Given the browser is set to a phone-sized viewport (for example 375px width), when C-101 logs in, sends messages, views sources, checks `"My tickets"`, and uses `"Talk to a person"`, `"New chat"`, and `"Log out"`, then all text, inputs, and buttons are readable and usable without horizontal scrolling or clipped controls.
  - **How checked:** Browser F12 Device Toolbar / Responsive view at about 375px width across login, chat, and `"My tickets"` screens.

## 5. Edge cases

- Submitting an empty or whitespace-only message is prevented (or does not trigger a broken request), and Send stays disabled while a request is in flight so double-clicks cannot send duplicate turns.
- Clicking `"Talk to a person"` twice in the same chat reuses the open ticket per T7 and displays its ticket number and status cleanly.
- Switching customers in the same browser (`Log out` as C-101, then log in as C-103) shows only C-103's name, fresh chat, and tickets, with nothing left over from C-101.
- If the backend returns `401` (expired or invalid token) or `429` (rate limit or lockout; the rate-limit implementation is Feature 8), the UI shows a clear message rather than hanging on `"typing…"`.
- If a ticket has no `staff_reply` yet (`null` or empty), `"My tickets"` displays a clean empty or pending state without breaking the layout.

## 6. Not included

- Streaming replies (word-by-word or token-by-token) in the web chat (Bonus).
- A staff web page or staff login/approval dashboard (Bonus).
- Real signup, real passwords, password resets, or SMS/email/WhatsApp login.
- Uploading new help pages from the website.
- Automated pytest tests for the frontend UI (Feature 7 verification is a manual browser checklist in `specs/07-web-chat/tasks.md`).
- Phase 2 guardrails and evals (G13 to G18 rate-limiting/lockout implementation and E1 to E3 eval runs are Feature 8, except keeping keys out of the web client per G18/W8).

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| Should the web chat be plain HTML/JS served by FastAPI or a Next.js app (choose one and record it)? | Plain HTML/JS served by FastAPI at `/`. `FRONTEND_ORIGIN` is used only for a separate origin. |

## 8. Change log

- v1 (2026-12-26): first version covering W1 to W8 and manual browser verification.

# Plan: Customer web chat

- Spec: specs/07-web-chat/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

- Build Feature 7 as a small static web chat in `web/` using plain HTML/JS/CSS, served by the FastAPI backend at `/` (Section 7 decision). `FRONTEND_ORIGIN` is kept only for a separate origin; the default local setup uses the same origin.
- The page talks only to the backend endpoints in `TECH-REQUIREMENTS-PHASE-2.md` section 4: `GET /api/health`, `POST /api/login`, `POST /api/logout`, `POST /api/chat`, `GET /api/tickets`. No direct calls to Gemini, Qdrant, or any other service.
- The browser keeps the session token only for the active login session and forgets it on `Log out` (and on failed/expired-token handling). The page never stores or displays API keys or secrets.
- Chat UI state is per-page session: conversation messages, current `chat_id`, loading/typing state, and the current reply's sources and ticket. `"New chat"` creates a fresh `chat_id` and clears the active conversation view.
- Verification is a manual browser checklist (`specs/07-web-chat/tasks.md`) because the UI is static web behavior. Automated pytest coverage stays limited to the backend endpoints the page uses (only add backend tests if an endpoint contract used by the page is missing); there are no frontend pytest tests.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `web/index.html` | New | Login screen, chat screen, message box/Send button, `"typing…"` area, sources/ticket display, `"My tickets"` view, `"Talk to a person"`, `"New chat"`, `"Log out"` |
| `web/app.js` | New | Browser logic: login/logout, token handling, chat requests, fresh `chat_id` on new chat, render replies/sources/tickets/ticket list, loading/disabled state, clear error messages |
| `web/styles.css` | New | Layout and phone-sized responsive styling (no secrets, no backend logic) |
| `copilot/api.py` | Changed | Serve `web/` at `/`; keep CORS configured for `FRONTEND_ORIGIN` only when a separate origin is used |
| `specs/07-web-chat/tasks.md` | New | Manual browser checklist for W1-W8, checked off while testing in the browser |

No new packages. No changes under `data/`. No keys or secrets in any `web/` file.

## 3. Data / browser state

- **Login/session state (browser):** entered `customer_id`, last 4 digits submitted to login only, returned `token`/`customer_id`/`name` kept for the active session, and cleared on logout.
- **Chat state (browser):** current `chat_id`, message list (user/assistant turns), per-reply `sources` and `ticket` from the current `/api/chat` response only.
- **Tickets view state (browser):** list returned by `GET /api/tickets` for the logged-in customer (`ticket_id`, `status`, `summary`, `order_id`, `staff_reply` only).
- **No secrets:** no `GOOGLE_API_KEY`, no `QDRANT_API_KEY`, no `AIza`/Gemini key material, no backend `.env` values in `web/` source, scripts, markup, or storage.

## 4. Rule-to-file / check map

| Rule | File(s) / browser check | Responsibility |
|---|---|---|
| W1 | `web/index.html`, `web/app.js`, `POST /api/login` | Login form (customer ID + last 4 digits); show the same clear error on wrong ID or wrong digits (A1); on success show chat as the logged-in customer |
| W2 | `web/index.html`, `web/app.js`, `POST /api/chat` | Show conversation + message box + Send; disable Send and show `"typing…"` while request is in flight; render reply when response arrives |
| W3 | `web/app.js`, `POST /api/chat` | Render `sources` under the answer that returned them; do not carry old sources forward to later messages |
| W4 | `web/app.js`, `POST /api/chat` | When response includes `ticket`, display ticket number and status in the chat |
| W5 | `web/index.html`, `web/app.js`, `GET /api/tickets` | `"My tickets"` view lists only own tickets with `ticket_id`, `status`, `summary`, `order_id`, `staff_reply`; no internal notes |
| W6 | `web/index.html`, `web/app.js`, `POST /api/chat` | `"Talk to a person"` triggers the handover flow (`asked_for_human`, T4/T5) and shows returned ticket number/status |
| W7 | `web/app.js`, `POST /api/logout` | `"New chat"` creates a fresh `chat_id` and clears active conversation; `"Log out"` calls `/api/logout` and forgets the token/session state |
| W8 | `web/*`, `copilot/api.py` (serve/CORS), browser DevTools checks | No keys/secrets in web files; only backend `/api/*` calls; `FRONTEND_ORIGIN` used only for a separate origin; phone-sized layout works |
| G18 | `web/*`, browser Sources/Network search | Confirm no Gemini/Qdrant/API key or secret appears in page source, JS, CSS, or browser storage; backend keeps keys server-side only |

## 5. Screens

- **Login screen:** customer ID input, last-4-digits input, submit action, clear error area.
- **Chat screen:** logged-in customer name/identity, conversation history, message box, Send button, `"typing…"` indicator, per-answer sources, ticket number/status display, `"Talk to a person"`, `"New chat"`, `"Log out"`, and access to `"My tickets"`.
- **My tickets view:** list of the logged-in customer's tickets with status and staff reply (and other allowed visible fields), with a clean empty/pending state when no staff reply exists.

## 6. Test plan

- **Manual browser checklist (primary):** `specs/07-web-chat/tasks.md` is checked off in a real browser. Evidence uses F12 Network, Sources/View Source, Application/Storage, and Device Toolbar (phone-sized viewport).
- **Automated backend checks (limited):** run existing pytest endpoint coverage for the endpoints the page uses (`/api/health`, `/api/login`, `/api/logout`, `/api/chat`, `/api/tickets`) if missing or affected; do not add frontend pytest/UI automation. Relevant existing suite is `tests/test_api.py` (and `tests/test_customer_agent.py` only where backend behavior is already covered).
- **No-secrets check (required):** search `web/` for `GOOGLE_API_KEY`, `QDRANT_API_KEY`, and `AIza` and confirm no matches; also confirm browser Network shows only backend `/api/*` requests.
- **Safety/data constraints:** no real customer data; no keys/secrets in `web/`; no changes to `data/`; Feature 7 verification does not use the real model.

## 7. Risks

- **Token handling leak:** token must be forgotten on logout and not logged or embedded; browser storage choice must be checked during W7-b/W8-a.
- **Stale UI state:** sources/tickets from a previous reply or previous customer must not remain after a new message, new chat, or logout/login switch.
- **CORS/origin mismatch:** the default same-origin setup serves the page from FastAPI at `/`; `FRONTEND_ORIGIN` is only for a separate origin and must match exactly when used.
- **False confidence from backend-only tests:** passing API tests does not verify W1-W8 UI behavior; the browser checklist remains required.

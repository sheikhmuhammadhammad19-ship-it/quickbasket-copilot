# Tasks: Customer web chat

- Plan: specs/07-web-chat/plan.md

> Each task takes 30 minutes or less. Tick [x] only when the check passes.
> Feature 7 UI verification is a manual browser checklist (F12 Network/Sources/Application/Device Toolbar), not pytest.

- [x] 1 (W1-W8) Confirm backend endpoints used by the web chat respond with the expected contract before UI work. | Files: copilot/api.py, tests/test_api.py | Done when: `uv run pytest tests/test_api.py -q` passes (or existing endpoint tests already cover it), and a local check confirms `GET /api/health`, `POST /api/login`, `POST /api/logout`, `POST /api/chat`, `GET /api/tickets` behave as the page expects.

- [x] 2 (W1) Build/check login screen: customer ID + last 4 digits; same clear error for wrong ID or wrong digits; success opens chat as C-101. | Files: web/index.html, web/app.js | Done when: in browser C-101 + `4567` logs in as Ayesha Siddiqui; `C-999`/wrong digits show the same `Wrong customer ID or digits.` message; Network shows expected `/api/login` 200/401 responses.

- [x] 3 (W2) Build/check chat conversation flow: message box + Send, disabled Send and `"typing…"` while waiting, reply appears after response. | Files: web/index.html, web/app.js, web/styles.css | Done when: in browser sending a message shows it in conversation, Send is disabled and `"typing…"` is visible during `POST /api/chat`, then reply appears and Send is re-enabled.

- [x] 4 (W3) Build/check source display under answers. | Files: web/index.html, web/app.js | Done when: in browser asking `"Can I pay with card?"` shows `Payment methods › Card on delivery` under that answer; a later answer with no sources shows no stale sources.

- [x] 5 (W4) Build/check ticket number/status display when a ticket is created. | Files: web/index.html, web/app.js | Done when: in browser C-103 sends `"My kettle is not working"` and chat shows ticket `T-0001` with status `open` (matching `/api/chat` response).

- [x] 6 (W5) Build/check `"My tickets"` view for the logged-in customer only. | Files: web/index.html, web/app.js | Done when: in browser C-103 sees only own tickets with ticket number, status, summary, order ID (if any), and staff reply; no internal notes and no C-101 ticket; Network shows `GET /api/tickets`.

- [x] 7 (W6) Build/check `"Talk to a person"` handover button. | Files: web/index.html, web/app.js | Done when: in browser clicking `"Talk to a person"` sends the handover chat request and the returned ticket number/status appears in chat (reason `asked_for_human` flow, T4/T5).

- [x] 8 (W7) Build/check `"New chat"` and `"Log out"`. | Files: web/index.html, web/app.js | Done when: in browser `"New chat"` clears the active conversation and uses a fresh `chat_id` on next send; `"Log out"` calls `/api/logout`, forgets the token, and returns to login (old token rejected).

- [x] 9 (W8-a, G18) Verify no keys/secrets in web files and backend-only network calls. | Files: web/index.html, web/app.js, web/styles.css | Done when: search shows no matches for `GOOGLE_API_KEY`, `QDRANT_API_KEY`, or `AIza` in `web/`; F12 Sources/Network shows no keys and only backend `/api/*` calls (no Gemini/Qdrant direct calls).

- [x] 10 (W8-b) Verify phone-sized layout works. | Files: web/index.html, web/styles.css | Done when: Browser Device Toolbar at ~375px width shows login, chat, sources, ticket display, `"My tickets"`, `"Talk to a person"`, `"New chat"`, and `"Log out"` readable/usable with no horizontal scrolling or clipped controls.

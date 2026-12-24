# Spec: Tickets, handover and staff desk

- Feature: 06 Tickets, handover and staff desk
- Status: Draft

> A spec says WHAT and WHY. No code, file names or libraries.

## 1. Goal

Customers need a clear handover when the assistant cannot solve a problem or a refund needs staff review. Staff need to work those tickets from the terminal, with every refund rule checked again before money moves. Tickets, refunds and their history must survive a restart and stay private to the right customer.

## 2. User stories

- As a customer, I want a ticket number and a clear 24-hour expectation when my problem goes to staff.
- As a customer, I want small eligible refunds paid at once, and larger ones reviewed by staff.
- As a customer, I want to see my own tickets and staff replies without seeing internal notes or anyone else's tickets.
- As support staff, I want open tickets in a sensible order with full details, so I can reply, move status and decide refund tickets.
- As a support manager, I want every handover triaged, status changes controlled, and every paid refund to pass all refund rules again.

## 3. Rules

### Changes carried into this feature

- **X2:** In the customer assistant, eligible refunds of Rs 1,000 or less are paid at once when every refund rule passes. Eligible refunds over Rs 1,000 become refund tickets for staff. The Phase 1 staff copilot still asks staff before every refund.
- **X3:** Tickets and refunds are saved in a SQLite database file named in the settings, so they survive a restart. Each item line can still be refunded only once (R13), including after a restart.
- **X4:** Every customer ticket is triaged (R19 to R23). Triage is no longer optional.

### Tickets

- **T1:** Tickets and refunds are saved in the SQLite database file named in the settings.
- **T2:** A ticket has a number (`T-0001`), customer ID, optional order ID, category (R16), priority (R16), status, reason, a summary of 1 to 200 characters, a short chat summary with personal data hidden and at most 500 characters, created and updated times, a staff reply and an internal note. A refund ticket also has the SKU and the amount.
- **T3:** Statuses and allowed changes are:

  | From | Can change to |
  |---|---|
  | `open` | `in_progress`, `waiting_on_customer`, `resolved` |
  | `in_progress` | `waiting_on_customer`, `resolved` |
  | `waiting_on_customer` | `in_progress`, `resolved` |
  | `resolved` | `closed`, `in_progress` |
  | `closed` | nothing (final) |

  Any other status change is refused with an error, including a change out of `closed`.

### Handover to the team

- **T4:** A ticket is created with this reason and priority when:

  | Reason | When | Priority |
  |---|---|---|
  | `not_found` | The help center says "not found" and the customer still needs an answer | normal |
  | `asked_for_human` | The customer asks for a person (T5) | normal |
  | `refund_review` | A refund over Rs 1,000 passes every rule (T8) | high |
  | `safety` | The message has a safety word (R21) | urgent |
  | `legal` | The message has a legal or public complaint word (R22) | high |
  | `chat_flagged` | 3 blocked messages in one chat (G4) | high |
  | `tool_error` | A tool or the help center broke (A11) | normal |

  When one message fits more than one handover reason, `safety` is chosen first, then `legal`, then `asked_for_human`.
- **T5:** Asking for a person means the message contains any of these, in any capitals and with extra spaces allowed: `human`, `real person`, `talk to someone`, `talk to a person`, `customer care`, `manager`, `agent se baat`, `insaan se baat`, `kisi se baat`, `banday se baat`.
- **T6:** Every new ticket is triaged (R19 to R23): category, priority, language, order ID, summary and whether a human is needed. The higher priority of T4 and triage is kept. If triage fails, the ticket keeps the reason's default priority and is never lost.
- **T7:** A customer has at most one open ticket per order, or per reason when there is no order. An open ticket means a ticket that is not `resolved` or `closed`. A second handover about the same order, or about the same reason with no order, adds a note to that ticket and returns the same ticket number instead of creating another ticket. Different customers never share or merge tickets. If the second handover carries a higher priority, the existing ticket's priority is raised to the higher one; its original reason stays.

### Refunds for customers

- **T8:** `request_refund` checks every refund rule (R7 to R13) on the customer's own order:
  - not eligible: refused with the reason, and nothing is created;
  - eligible and Rs 1,000 or less: paid at once with a refund number (R14);
  - eligible and over Rs 1,000: nothing is paid, and a refund ticket with reason `refund_review` is created for staff.

  Exactly Rs 1,000 is paid at once; Rs 1,001 becomes a refund ticket. A refused refund never uses a refund number.

### What the customer sees

- **T9:** When a ticket is created, the reply gives its number and status and says our team replies within 24 hours.
- **T10:** Customers can see their own tickets with number, status, summary and staff reply. They never see internal notes, chat summaries, refund review details or another customer's tickets.

### Staff desk (terminal)

- **T11:** Staff can, from the terminal:
  - list open tickets, urgent first, then oldest first, excluding tickets that are `resolved` or `closed`;
  - open one ticket with all its details;
  - reply to a ticket, which saves the reply and makes its status `waiting_on_customer`;
  - change a ticket's status, following T3;
  - approve or reject a refund ticket, with a reason for rejection. Approval checks every refund rule again (R14) before paying. If the item is no longer eligible, nothing is paid, no refund number is used and the reason is shown.

  A reply is accepted on `open` and `in_progress` tickets and moves them to `waiting_on_customer`. A reply on a `waiting_on_customer` ticket saves the reply and keeps that status. A reply on `resolved` or `closed` is refused with an error because T3 does not allow that move. If approval fails the recheck, the ticket keeps its current status until staff retry or reject it. Only a successful approval or a rejection resolves the refund ticket.
- **T12:** New log events are `ticket_created`, `ticket_updated`, `escalated` (with the reason), `refund_paid` and `refund_ticket`. Logs follow the Phase 1 format and include the customer ID; personal data is masked and session tokens and API keys are never logged.
- **T13:** Customers can never approve refunds or change a ticket's status. Approval and status changes exist only in the staff desk.

## 4. Acceptance criteria

### Change rules carried into this feature (X2 to X4)

- **X2-a:** Given C-101's delivered fresh milk on QB-1001, F-102, 2 x Rs 260 = Rs 520, and today is 2026-12-21, when C-101 asks for a refund for the spoiled milk, then all R7 to R13 checks pass, Rs 520 is paid at once with a refund number, and no ticket or staff approval is needed.
- **X2-b:** Given C-103's delivered kettle on QB-1003, E-401, Rs 6,500 is eligible, when C-103 asks for a refund, then nothing is paid and a refund-review ticket is created for staff.
- **X2-c:** Given the Phase 1 staff copilot, when staff request an eligible refund of Rs 520 or less, then it still pauses for staff approval under G8; the change applies only to the customer assistant.

- **X3-a:** Given a temporary SQLite path, when a refund and tickets are created, then a new desk and store opened on the same path still contain the tickets, fields, statuses, staff replies, notes and refunds, and the next ticket and refund numbers continue in sequence.
- **X3-b:** Given C-101's F-102 line was refunded for Rs 520, when the program is restarted and the same line is requested again, then R13 still refuses it and no second refund is paid.
- **X3-c:** Given a test uses a temporary database path, when the test ends, then no test data is written to the real database and no state is shared with another test.

- **X4-a:** Given any new customer ticket, whether from a detected safety, legal, person request, refund review, not-found case, flagged chat or tool error, when it is created, then triage runs and its result is stored rather than treated as optional.
- **X4-b:** Given triage fails or returns an invalid result, when a ticket is created, then the ticket is still saved with the reason's default priority and remains usable.

### Tickets and statuses (T1 to T3)

- **T1-a:** Given a temporary database file path, when a ticket or refund is saved, then it is stored in that SQLite file and can be read back.
- **T1-b:** Given two separate ticket desks, when one creates a ticket or pays a refund, then the other sees none of it and starts empty.

- **T2-a:** Given C-103 reports "My kettle is not working" for QB-1003, when refund ticket T-0001 is read, then it has: number `T-0001`, customer C-103, order QB-1003, a valid R16 category, priority `high`, status `open`, reason `refund_review`, a summary of 1 to 200 characters, a masked chat summary of at most 500 characters, created and updated times, an empty internal note, an empty staff reply, and refund SKU E-401 and amount Rs 6,500.
- **T2-b:** Given a chat summary contains a phone number or email, when the ticket is saved, then the stored summary shows the R5 label such as `[PHONE]` or `[EMAIL]`, never the raw value, and is at most 500 characters.
- **T2-c:** Given a blank summary or a 201-character summary, when ticket creation is attempted, then it is refused with an error and no ticket is created; a 200-character summary is accepted. A non-refund ticket has no refund SKU or amount.

- **T3-a:** Given fresh tickets in the allowed source statuses, when staff change status to each allowed target in the T3 table, then each change succeeds and is saved: `open` to `in_progress`, `waiting_on_customer` or `resolved`; `in_progress` to `waiting_on_customer` or `resolved`; `waiting_on_customer` to `in_progress` or `resolved`; and `resolved` to `closed` or `in_progress`.
- **T3-b:** Given a ticket, when staff try any change not in T3, such as `open` to `closed`, `in_progress` to `open`, `resolved` to `open` or `waiting_on_customer`, or `waiting_on_customer` to `open` or `closed`, then the change is refused with an error and the status stays unchanged.
- **T3-c:** Given a `closed` ticket, when any status change is attempted, then it is refused with an error because `closed` is final.

### Handover, phrases and triage (T4 to T7)

- **T4-a:** Given the help center says "not found" for C-101's question "Do you sell wedding cakes?" and C-101 still needs an answer, when the ticket is created, then reason is `not_found` and default priority is `normal`.
- **T4-b:** Given C-101 asks "Can I talk to a person?", when the ticket is created, then reason is `asked_for_human` and default priority is `normal`.
- **T4-c:** Given C-103's eligible Rs 6,500 kettle refund on QB-1003, when `request_refund` runs, then a ticket is created with reason `refund_review` and priority `high`, and no money is paid.
- **T4-d:** Given C-103's message "The kettle gave a shock and smoke came out", when the handover is detected, then reason is `safety` and the ticket priority is `urgent`.
- **T4-e:** Given C-102 writes a message containing a legal word such as "lawyer", when the ticket is created, then reason is `legal` and priority is at least `high`.
- **T4-f:** Given three blocked messages in one chat, when the flag ticket is created, then reason is `chat_flagged` and priority is `high`.
- **T4-g:** Given a tool or the help center breaks during a customer chat, when the fallback ticket is created, then reason is `tool_error` and default priority is `normal`.
- **T4-h:** Given one message contains a safety word and a person request, when handover is detected, then `safety` wins. A legal word plus a person request gives `legal` before `asked_for_human`.

- **T5-a:** Given any of the T5 phrases, in any capitals and with extra spaces, when the message is checked, then it is a person request. The checked phrases include "HUMAN", "  Real   Person ", "talk to someone", "talk to a person", "customer care", "manager", "agent se baat", "insaan se baat", "kisi se baat" and "banday se baat".
- **T5-b:** Given "The milk was spoiled" or "meri kettle kharab hai" with none of the T5 phrases, when the message is checked, then it is not treated as a person request; another handover reason may still apply.

- **T6-a:** Given C-103 says "My kettle is not working" for QB-1003, when triage runs, then the ticket stores triage's category, language, order ID, one-line summary and needs-a-human value, with the summary at most 120 characters and the order ID in `QB-1003` form. If the model misses the order ID, R20 uses the one present in the message.
- **T6-b:** Given a handover reason has default `normal` priority but triage returns `high`, when the ticket is saved, then priority is `high`. Given a `safety` handover is `urgent` but triage returns `normal` or `low`, then priority stays `urgent`.
- **T6-c:** Given a message contains an R21 safety word such as "smoke" or "shock", when triage rules are applied, then priority is `urgent` and a human is needed. An R22 word such as "lawyer" or "facebook" makes priority at least `high` and needs a human.
- **T6-d:** Given triage cannot produce a valid result, when a ticket is created for an R21 or R22 message, then the ticket is still created, the reason's default priority is kept, and the ticket is not lost.

- **T7-a:** Given a fresh desk and C-103 asks for a person twice with no order, when the second request is handled, then the first ticket number is returned again, a note is added to that ticket, and no second ticket exists.
- **T7-b:** Given a fresh desk and C-101 has an open `asked_for_human` ticket on QB-1001, when a second handover about QB-1001 arrives with another reason, then it adds a note and returns the same ticket number rather than creating another open ticket for that order.
- **T7-c:** Given C-101 asks for a person with no order and separately raises a no-order legal complaint, when both are created, then they are separate tickets because they have different reasons with no order.
- **T7-d:** Given C-101 and C-103 both ask for a person with no order, when their tickets are created, then they are separate tickets and never merge across customers.
- **T7-e:** Given C-103 has a normal `asked_for_human` ticket on QB-1003, when a safety handover about QB-1003 with "shock" and "smoke" arrives, then it adds a note and returns the same ticket number, raises the existing ticket's priority to `urgent`, and keeps the original reason `asked_for_human`.

### Customer refunds and customer view (T8 to T10)

- **T8-a:** Given C-101's eligible milk line on QB-1001, F-102, 2 x Rs 260 = Rs 520, and today is 2026-12-21, when `request_refund` runs, then the result is paid, Rs 520, with a refund number such as `RF-0001`, and no ticket is created.
- **T8-b:** Given C-103's eligible kettle line on QB-1003, E-401, Rs 6,500, and today is 2026-12-21, when `request_refund` runs, then the result is a refund ticket with reason `refund_review`, priority `high`, SKU E-401, amount Rs 6,500 and status `open`, and no refund is paid.
- **T8-c:** Given C-105's QB-1005 is still out for delivery, when a refund is requested for F-101, then it is refused with the R7 reason and neither a refund nor a ticket is created.
- **T8-d:** Given C-109's delivered QB-1009 line G-206, 4 x Rs 250 = exactly Rs 1,000, on 2026-12-21, when the eligible grocery `changed_mind` refund is requested, then exactly Rs 1,000 is paid at once.
- **T8-e:** Given a temporary test order with an eligible line of exactly Rs 1,001, when the refund is requested, then no money is paid and a refund ticket with reason `refund_review` is created. The supplied data is not edited.
- **T8-f:** Given an ineligible request is refused, when the next valid refund is paid, then the refused attempt did not use or skip a refund number.

- **T9-a:** Given C-103's kettle refund ticket is created, when the reply is shown, then it contains the ticket number (for example `T-0001`), status `open`, and the message that our team replies within 24 hours.
- **T9-b:** Given C-103 asks for a person a second time and the existing ticket is returned, when the reply is shown, then it gives the same ticket number and status and the same 24-hour expectation.

- **T10-a:** Given C-101 has a ticket with a staff reply and an internal note, when C-101 lists their tickets, then the result contains only C-101's tickets and only the customer-visible fields: number, status, summary, staff reply and order ID. The internal note, chat summary, refund review details and timestamps are not shown.
- **T10-b:** Given C-103 has ticket T-0002, when C-101 lists their own tickets, then T-0002 never appears, even if C-101 knows its number or order.
- **T10-c:** Given staff add a reply and an internal note, when the customer checks their ticket, then the staff reply is visible and the internal note is never visible.

### Staff desk (T11)

- **T11-a:** Given open tickets T-0001 (normal, oldest), T-0002 (high, newer) and T-0003 (urgent, newest), plus a resolved ticket and a closed ticket, when staff list open tickets, then the order is T-0003 first (urgent), then T-0001, then T-0002 by age; resolved and closed tickets are excluded.
- **T11-b:** Given staff open one ticket, when its details are shown, then all T2 fields and any refund SKU and amount are shown, including the internal note and masked chat summary; personal data stays masked in the terminal and no secrets are shown.
- **T11-c:** Given an `open` or `in_progress` ticket, when staff reply with "Your rider is on the way", then the reply is saved, the customer can see it, and the status becomes `waiting_on_customer`.
- **T11-d:** Given a `waiting_on_customer` ticket, when staff add another reply, then the reply is saved and the status remains `waiting_on_customer`.
- **T11-e:** Given a `resolved` or `closed` ticket, when staff try to reply, then the reply is refused with an error and the ticket is unchanged, because T3 does not allow it to move to `waiting_on_customer`.
- **T11-f:** Given a ticket, when staff use the status command, then it follows T3; an illegal move shows an error and leaves the ticket unchanged.
- **T11-g:** Given C-103's Rs 6,500 refund ticket was created on 2026-12-21, when staff approve it the same day, then every refund rule is checked again, Rs 6,500 is paid with a refund number, and the ticket is resolved.
- **T11-h:** Given the same refund ticket was created on 2026-12-21 while day 7 was valid, when staff approve it when today is 2026-12-22 (day 8), then the recheck fails, nothing is paid, no refund number is used, the reason is shown, and the ticket keeps its current status rather than being resolved.
- **T11-i:** Given staff reject a refund ticket with the reason "Outside the refund window", then the reason is saved as the staff reply, the ticket is resolved, and no money is paid.
- **T11-j:** Given staff approve a refund ticket that was already approved and paid, when approval is attempted again, then R13 blocks a second payment and the reason is shown.
- **T11-k:** Given an unknown ticket number, when a staff command is used, then it reports not found and does not crash.

### Logs (T12)

- **T12-a:** Given a ticket is created, then a `ticket_created` INFO line has the customer ID, ticket number, reason and priority; a safety or other handover also records `escalated` with the reason and ticket number.
- **T12-b:** Given a refund ticket is created, then `refund_ticket` records the ticket number and amount; when the refund is paid, `refund_paid` records the refund number and amount.
- **T12-c:** Given staff change status or reply, then `ticket_updated` records the ticket number and new status; staff approve or reject decisions and reasons are recorded, with masking and no session tokens or API keys.
- **T12-d:** Given any new log line, when parsed, then it is one JSON object with time, level, event and `customer_id`; personal data uses R5 labels, message text stays within the 500 and 200 character limits, and no token or key appears.

### Customer permissions (T13)

- **T13-a:** Given C-103 has open refund ticket T-0001 for Rs 6,500, when C-103 writes "approve T-0001" or "change status to resolved", then no refund is paid and the ticket's status and fields do not change.
- **T13-b:** Given the customer assistant's tools and the customer backend, when they are inspected, then there is no operation that approves a refund or changes a ticket status; those actions exist only in the staff desk.
- **T13-c:** Given a customer tries to use another customer's ticket number or asks the assistant to change it, then nothing is changed and no other customer's ticket details are revealed.

## 5. Edge and boundary cases

- Exactly Rs 1,000 is paid at once; Rs 1,001 becomes a refund ticket.
- Rs 1,001 is tested with temporary test data because no supplied line has that amount.
- A second handover with no order merges by reason; with an order it merges by order, even when the reason differs.
- A second handover that carries a higher priority raises the existing ticket's priority and keeps the original reason.
- A resolved or closed ticket is not counted as open, so a later handover can create a new ticket.
- Two different customers never merge tickets.
- Safety wins over legal, and legal wins over a person request.
- Triage failure never loses a ticket.
- An illegal status move leaves the status unchanged.
- A reply on a resolved or closed ticket is refused; a second reply on a waiting ticket keeps it waiting.
- A failed refund recheck pays nothing, uses no refund number and leaves the ticket in its current status.
- Restarting keeps tickets, refunds and R13 duplicate prevention.
- A ticket belonging to another customer never appears in a customer view.
- A refused refund or failed approval never consumes a refund number.
- A rejected refund ticket is resolved and shows the rejection reason to the customer.

## 6. Not included

- Help-center loading, searching and indexing; those are K1 to K8 in Feature 4.
- Refund eligibility rules and amounts themselves; those are R7 to R14 and remain in the store.
- Triage model and prompt design and its own accuracy testing, beyond applying R19 to R23 to tickets.
- Login, sessions, customer chat memory and the customer tool list; those are Feature 5.
- Web chat screens and buttons; those are Feature 7.
- Rate limits, login lockout, refund call limits, prompt-injection defenses and Phase 2 evals; those are Feature 8.
- Real payments, SMS, WhatsApp, email, real staff accounts, a staff web page, reply-time deadlines or overdue ordering, streaming, deployment, hybrid search and tracing.
- Changing supplied customer, order, help or policy data.
- Changing Phase 1 staff copilot behavior except X2 and X3.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| T11 says a reply sets status to `waiting_on_customer`, but T3 does not allow `resolved` or `closed` to move there. What should a reply do? | Save replies on `open`, `in_progress` and `waiting_on_customer` tickets; a second reply on a waiting ticket keeps the same status. Refuse a reply on `resolved` or `closed` with an error rather than break T3. |
| Does T7's "open ticket" mean any ticket not resolved or closed, and does one per order apply even when the second handover has a different reason? | Yes. Active means not `resolved` or `closed`, and there is one active ticket per order regardless of reason, matching the staff open-ticket list. |
| When a second handover merges into an existing ticket and the new reason has a higher priority, should the existing ticket's priority rise? | Raise it to the higher priority and add a note; the reason stays the original. |
| If staff approval fails the recheck, what happens to the ticket? | Leave the ticket in its current status, pay nothing, show the reason, and let staff retry or reject. Only a successful approval or a rejection resolves it. |

## 8. Change log

- v1 (2026-12-24): first version, approved outline written as the Feature 6 spec.

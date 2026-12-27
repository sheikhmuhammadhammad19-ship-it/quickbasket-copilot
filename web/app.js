// Login (W1) + chat conversation (W2). No API keys or secrets. Backend /api/* only.
// Session state is kept in memory only (never localStorage/sessionStorage).

const LOGIN_ERROR_MESSAGE = "Wrong customer ID or digits.";

let sessionToken = null;
let currentCustomer = null;
let currentChatId = null;

const loginScreen = document.getElementById("login-screen");
const chatScreen = document.getElementById("chat-screen");
const loginForm = document.getElementById("login-form");
const customerIdInput = document.getElementById("customer-id");
const last4Input = document.getElementById("last4");
const loginError = document.getElementById("login-error");
const customerName = document.getElementById("customer-name");
const conversation = document.getElementById("conversation");
const typingIndicator = document.getElementById("typing-indicator");
const chatError = document.getElementById("chat-error");
const chatForm = document.getElementById("chat-form");
const messageInput = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const myTicketsButton = document.getElementById("my-tickets-button");
const ticketsPanel = document.getElementById("tickets-panel");
const chatPanel = document.getElementById("chat-panel");
const ticketsList = document.getElementById("tickets-list");
const ticketsStatus = document.getElementById("tickets-status");
const backToChatButton = document.getElementById("back-to-chat-button");
const talkToPersonButton = document.getElementById("talk-to-person-button");
const newChatButton = document.getElementById("new-chat-button");
const logoutButton = document.getElementById("logout-button");

function showLoginError(message) {
  loginError.textContent = message;
}

function clearLoginError() {
  loginError.textContent = "";
}

function showChatError(message) {
  chatError.textContent = message;
}

function clearChatError() {
  chatError.textContent = "";
}

async function rateLimitMessage(response, fallback) {
  if (response.status !== 429) {
    return fallback;
  }
  try {
    const body = await response.json();
    if (typeof body.detail === "string" && body.detail.trim()) {
      return body.detail.trim();
    }
  } catch (_error) {
    // Use the fallback when the response body is not JSON.
  }
  return fallback;
}

function createChatId() {
  if (window.crypto && typeof window.crypto.randomUUID === "function") {
    return "chat-" + window.crypto.randomUUID();
  }
  return "chat-" + String(Date.now());
}

function setTyping(isTyping) {
  typingIndicator.classList.toggle("hidden", !isTyping);
  sendButton.disabled = isTyping;
  messageInput.disabled = isTyping;
  talkToPersonButton.disabled = isTyping;
  newChatButton.disabled = isTyping;
  logoutButton.disabled = isTyping;
}

function appendMessage(role, text, ticket, sources) {
  const item = document.createElement("div");
  item.className = "message message-" + role;

  const label = document.createElement("p");
  label.className = "message-role";
  label.textContent = role === "user" ? "You" : "Support";

  const body = document.createElement("p");
  body.className = "message-text";
  body.textContent = text;

  item.appendChild(label);
  item.appendChild(body);

  if (Array.isArray(sources) && sources.length > 0) {
    const sourcesBlock = document.createElement("div");
    sourcesBlock.className = "message-sources";
    for (const source of sources) {
      if (typeof source === "string" && source) {
        const line = document.createElement("p");
        line.className = "message-source";
        line.textContent = source;
        sourcesBlock.appendChild(line);
      }
    }
    if (sourcesBlock.childNodes.length > 0) {
      item.appendChild(sourcesBlock);
    }
  }

  if (ticket && typeof ticket.ticket_id === "string" && typeof ticket.status === "string") {
    const ticketLine = document.createElement("p");
    ticketLine.className = "message-ticket";
    ticketLine.textContent = "Ticket " + ticket.ticket_id + " · status: " + ticket.status;
    item.appendChild(ticketLine);
  }

  conversation.appendChild(item);
  conversation.scrollTop = conversation.scrollHeight;
}

function showChatPanel() {
  ticketsPanel.classList.add("hidden");
  chatPanel.classList.remove("hidden");
}

function showTicketsPanel() {
  chatPanel.classList.add("hidden");
  ticketsPanel.classList.remove("hidden");
}

function resetTicketsView() {
  ticketsList.textContent = "";
  ticketsStatus.textContent = "";
  showChatPanel();
}

function renderTickets(tickets) {
  ticketsList.textContent = "";
  ticketsStatus.textContent = "";

  if (!Array.isArray(tickets) || tickets.length === 0) {
    ticketsStatus.textContent = "No tickets yet.";
    return;
  }

  for (const ticket of tickets) {
    const card = document.createElement("div");
    card.className = "ticket-card";

    const idLine = document.createElement("p");
    idLine.className = "ticket-field";
    idLine.textContent = "Ticket: " + (ticket.ticket_id || "");

    const statusLine = document.createElement("p");
    statusLine.className = "ticket-field";
    statusLine.textContent = "Status: " + (ticket.status || "");

    const summaryLine = document.createElement("p");
    summaryLine.className = "ticket-field";
    summaryLine.textContent = "Summary: " + (ticket.summary || "");

    card.appendChild(idLine);
    card.appendChild(statusLine);
    card.appendChild(summaryLine);

    if (ticket.order_id) {
      const orderLine = document.createElement("p");
      orderLine.className = "ticket-field";
      orderLine.textContent = "Order ID: " + ticket.order_id;
      card.appendChild(orderLine);
    }

    const replyLine = document.createElement("p");
    replyLine.className = "ticket-field";
    const reply = typeof ticket.staff_reply === "string" ? ticket.staff_reply.trim() : "";
    replyLine.textContent = "Staff reply: " + (reply ? reply : "No reply yet.");
    card.appendChild(replyLine);

    ticketsList.appendChild(card);
  }
}

function showChatScreen(name) {
  customerName.textContent = name;
  loginScreen.classList.add("hidden");
  chatScreen.classList.remove("hidden");
}

function showLoginScreen() {
  chatScreen.classList.add("hidden");
  loginScreen.classList.remove("hidden");
}

function startNewChat() {
  currentChatId = createChatId();
  conversation.textContent = "";
  clearChatError();
  setTyping(false);
  messageInput.value = "";
  showChatPanel();
}

function clearSessionState() {
  sessionToken = null;
  currentCustomer = null;
  currentChatId = null;
  conversation.textContent = "";
  messageInput.value = "";
  customerIdInput.value = "";
  last4Input.value = "";
  clearChatError();
  clearLoginError();
  ticketsList.textContent = "";
  ticketsStatus.textContent = "";
  customerName.textContent = "";
  setTyping(false);
  showChatPanel();
  showLoginScreen();
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearLoginError();

  const customerId = customerIdInput.value.trim();
  const last4 = last4Input.value.trim();

  if (!customerId || !last4) {
    showLoginError(LOGIN_ERROR_MESSAGE);
    return;
  }

  try {
    const response = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ customer_id: customerId, last4: last4 }),
    });

    if (response.status === 401) {
      showLoginError(LOGIN_ERROR_MESSAGE);
      return;
    }

    if (!response.ok) {
      showLoginError(
        await rateLimitMessage(
          response,
          "Something went wrong. Please try again."
        )
      );
      return;
    }

    const data = await response.json();
    sessionToken = data.token;
    currentCustomer = { customer_id: data.customer_id, name: data.name };
    currentChatId = createChatId();
    conversation.textContent = "";
    clearChatError();
    setTyping(false);
    messageInput.value = "";
    resetTicketsView();
    showChatScreen(data.name);
  } catch (_error) {
    showLoginError("Something went wrong. Please try again.");
  }
});

async function sendChatMessage(message) {
  const trimmed = message.trim();
  if (!trimmed || !currentChatId || !sessionToken) {
    return;
  }

  clearChatError();
  appendMessage("user", trimmed);
  messageInput.value = "";
  setTyping(true);

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + sessionToken,
      },
      body: JSON.stringify({ chat_id: currentChatId, message: trimmed }),
    });

    if (response.status === 401) {
      showChatError("Your session has expired. Please log in again.");
      return;
    }

    if (!response.ok) {
      showChatError(
        await rateLimitMessage(
          response,
          "Something went wrong. Please try again."
        )
      );
      return;
    }

    const data = await response.json();
    appendMessage("assistant", typeof data.reply === "string" ? data.reply : "", data.ticket, data.sources);
  } catch (_error) {
    showChatError("Something went wrong. Please try again.");
  } finally {
    setTyping(false);
  }
}

chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  await sendChatMessage(messageInput.value);
});

talkToPersonButton.addEventListener("click", async () => {
  await sendChatMessage("Talk to a person");
});

myTicketsButton.addEventListener("click", async () => {
  clearChatError();
  ticketsStatus.textContent = "Loading tickets...";
  ticketsList.textContent = "";
  showTicketsPanel();

  if (!sessionToken) {
    ticketsStatus.textContent = "Your session has expired. Please log in again.";
    return;
  }

  try {
    const response = await fetch("/api/tickets", {
      method: "GET",
      headers: {
        "Authorization": "Bearer " + sessionToken,
      },
    });

    if (response.status === 401) {
      ticketsStatus.textContent = "Your session has expired. Please log in again.";
      return;
    }

    if (!response.ok) {
      ticketsStatus.textContent = "Could not load tickets. Please try again.";
      return;
    }

    const data = await response.json();
    renderTickets(data.tickets);
  } catch (_error) {
    ticketsStatus.textContent = "Could not load tickets. Please try again.";
  }
});

backToChatButton.addEventListener("click", () => {
  showChatPanel();
});

newChatButton.addEventListener("click", () => {
  if (!sessionToken) {
    return;
  }
  startNewChat();
});

logoutButton.addEventListener("click", async () => {
  const token = sessionToken;
  clearSessionState();

  if (!token) {
    return;
  }

  try {
    await fetch("/api/logout", {
      method: "POST",
      headers: {
        "Authorization": "Bearer " + token,
      },
    });
  } catch (_error) {
    // Session is already cleared locally; server-side token may expire separately.
  }
});

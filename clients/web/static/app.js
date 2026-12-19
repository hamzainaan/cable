"use strict";

const token = location.hash.slice(1);
const TYPING_SHOWN = 5000;
const TYPING_EVERY = 3000;
const RECEIPTS = { sending: "Sending", sent: "Sent", delivered: "Delivered", failed: "Not sent" };
const $ = (id) => document.getElementById(id);

const state = {
  name: null,
  fingerprint: null,
  relay: null,
  active: null,
  peers: new Map(),
  history: new Map(),
  lastTyping: 0,
};

async function call(action, data = {}) {
  const response = await fetch(`/api/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Cable-Token": token },
    body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || response.statusText);
  return result;
}

function toast(text) {
  const box = $("toast");
  box.textContent = text;
  box.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (box.hidden = true), 4000);
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function peer(name) {
  if (!state.peers.has(name)) {
    state.peers.set(name, { fingerprint: null, online: true, unread: 0, typingUntil: 0, early: new Set() });
  }
  if (!state.history.has(name)) state.history.set(name, []);
  return state.peers.get(name);
}

function status(info) {
  if (!info) return "idle";
  if (!info.online) return "offline";
  return info.fingerprint ? "secured" : "waiting";
}

function record(name, entry) {
  peer(name);
  const stored = { time: new Date(), ...entry };
  state.history.get(name).push(stored);
  if (name !== state.active && entry.kind === "in") state.peers.get(name).unread += 1;
  return stored;
}

function deliver(name, id) {
  const entry = state.history.get(name).find((item) => item.kind === "out" && item.id === id);
  if (entry) entry.state = "delivered";
  else peer(name).early.add(id);
}

function forgetReceipts(name) {
  peer(name).early.clear();
  for (const entry of state.history.get(name)) {
    if (entry.kind === "out") entry.id = null;
  }
}

function select(name) {
  state.active = name;
  if (name) peer(name).unread = 0;
  render();
}

function reset() {
  state.peers.clear();
  state.history.clear();
  state.active = null;
}

function renderPeers() {
  const list = $("peer-list");
  list.replaceChildren();
  for (const [name, info] of state.peers) {
    const item = element("li", name === state.active ? "peer active" : "peer");
    const button = element("button");
    button.type = "button";
    button.append(element("span", `strand ${status(info)}`));
    button.append(element("span", "peer-name", name));
    if (info.unread) button.append(element("span", "badge", String(info.unread)));
    button.addEventListener("click", () => select(name));
    item.append(button);
    list.append(item);
  }
}

const statusText = {
  idle: () => "Open a tunnel to someone on the relay.",
  waiting: (name) => `Waiting for ${name} to answer.`,
  secured: (name) => `Read both fingerprints aloud with ${name}. If they match, nobody is in between.`,
  offline: (name) => `${name} is offline. Open the tunnel again when they are back.`,
};

const emptyText = {
  idle: () => "Ask a friend for their name on the relay, then open a tunnel.",
  waiting: () => "",
  secured: (name) => `Messages are sealed on this computer and opened only by ${name}.`,
  offline: () => "",
};

function renderLink(name, info) {
  const current = status(info);
  const link = $("link");
  if (link.dataset.state !== current) link.dataset.state = current;
  $("link-me").textContent = state.name || "";
  $("link-my-fingerprint").textContent = state.fingerprint || "";
  $("peer-name").textContent = name || "No tunnel";
  $("peer-fingerprint").textContent = (info && info.fingerprint) || "";
  $("link-status").textContent = statusText[current](name);
  $("empty").textContent = emptyText[current](name);
  for (const field of $("send-form").elements) field.disabled = current !== "secured";
}

function renderMessages(name) {
  const list = $("messages");
  list.replaceChildren();
  for (const entry of (name && state.history.get(name)) || []) {
    const item = element("li", `message ${entry.kind}`);
    const meta = element("span", "meta");
    if (entry.kind === "out") meta.append(element("span", `receipt ${entry.state}`, RECEIPTS[entry.state]));
    meta.append(element("time", "", entry.time.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })));
    item.append(element("span", "text", entry.text), meta);
    list.append(item);
  }
  list.scrollTop = list.scrollHeight;
}

function renderTyping(name, info) {
  const typing = info && info.typingUntil > Date.now();
  $("typing").textContent = typing ? `${name} is typing…` : "";
}

function render() {
  const connected = Boolean(state.name);
  $("connect-view").hidden = connected;
  $("chat-view").hidden = !connected;
  if (!connected) return;
  $("my-name").textContent = state.name;
  $("my-relay").textContent = state.relay || "";
  const name = state.active;
  renderPeers();
  renderLink(name, name ? state.peers.get(name) : null);
  renderMessages(name);
  renderTyping(name, name ? state.peers.get(name) : null);
}

function applyState(event) {
  const form = $("connect-form");
  if (!form.host.value) form.host.value = event.defaults.host || "";
  if (!form.port.value) form.port.value = event.defaults.port;
  state.name = event.name;
  state.fingerprint = event.fingerprint;
  state.relay = event.relay;
  if (!event.name) return reset();
  for (const [name, fingerprint] of Object.entries(event.peers)) peer(name).fingerprint = fingerprint;
  for (const [name, info] of state.peers) {
    if (!(name in event.peers)) info.fingerprint = null;
  }
}

const handlers = {
  state: applyState,
  secured(event) {
    const info = peer(event.peer);
    info.fingerprint = event.fingerprint;
    info.online = true;
    forgetReceipts(event.peer);
    if (event.changed) record(event.peer, { kind: "warning", text: `${event.peer} has a new fingerprint. Check it again.` });
    record(event.peer, { kind: "system good", text: `Tunnel to ${event.peer} is ready.` });
    if (!state.active) state.active = event.peer;
  },
  message(event) {
    const info = peer(event.peer);
    info.online = true;
    info.typingUntil = 0;
    record(event.peer, { kind: "in", text: event.text });
  },
  typing(event) {
    peer(event.peer).typingUntil = Date.now() + TYPING_SHOWN;
    setTimeout(render, TYPING_SHOWN + 50);
  },
  delivered(event) {
    deliver(event.peer, event.id);
  },
  unreachable(event) {
    const info = peer(event.peer);
    if (event.reason === "offline") {
      info.online = false;
      info.fingerprint = null;
    }
    record(event.peer, { kind: "warning", text: `${event.peer} is ${event.reason}.` });
  },
  rejected(event) {
    record(event.peer, { kind: "warning", text: `Dropped data from ${event.peer}: ${event.reason}.` });
  },
  closed(event) {
    toast(`Disconnected: ${event.reason}`);
  },
};

function listen() {
  const events = new EventSource(`/api/events?token=${encodeURIComponent(token)}`);
  events.onmessage = (message) => {
    const event = JSON.parse(message.data);
    handlers[event.type]?.(event);
    render();
  };
  events.onerror = () => toast("Lost the local bridge. Trying again…");
}

function guard(action) {
  return async (event) => {
    event.preventDefault();
    try {
      await action(event.currentTarget);
    } catch (error) {
      toast(error.message);
    }
  };
}

$("connect-form").addEventListener(
  "submit",
  guard((form) =>
    call("connect", {
      host: form.host.value.trim(),
      port: Number(form.port.value),
      name: form.elements.namedItem("name").value,
    }),
  ),
);

$("open-form").addEventListener(
  "submit",
  guard(async (form) => {
    const name = form.peer.value.trim().toLowerCase();
    await call("open", { peer: name });
    const info = peer(name);
    info.online = true;
    info.fingerprint = null;
    record(name, { kind: "system", text: `Offer sent to ${name}.` });
    form.reset();
    select(name);
  }),
);

$("send-form").addEventListener(
  "submit",
  guard(async (form) => {
    const text = form.text.value;
    const target = state.active;
    if (!text.trim() || !target) return;
    const entry = record(target, { kind: "out", text, state: "sending", id: null });
    form.reset();
    state.lastTyping = 0;
    render();
    form.text.focus();
    try {
      const { id } = await call("send", { peer: target, text });
      entry.id = id;
      entry.state = peer(target).early.delete(id) ? "delivered" : "sent";
    } catch (error) {
      entry.state = "failed";
      record(target, { kind: "warning", text: `Not sent: ${error.message}` });
    }
    render();
  }),
);

$("send-form").text.addEventListener("input", (event) => {
  const target = state.active;
  if (!target || !event.target.value.trim() || Date.now() - state.lastTyping < TYPING_EVERY) return;
  state.lastTyping = Date.now();
  call("typing", { peer: target }).catch(() => {});
});

$("burn").addEventListener(
  "click",
  guard(async () => {
    await call("burn");
    reset();
    render();
    toast("All tunnel keys are gone.");
  }),
);

$("disconnect").addEventListener("click", guard(() => call("disconnect")));

if (token) {
  listen();
} else {
  document.body.replaceChildren(element("p", "missing", "Open the link that the cable web client printed in your terminal."));
}

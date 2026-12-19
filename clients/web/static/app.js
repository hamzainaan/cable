"use strict";

const token = location.hash.slice(1);
const $ = (id) => document.getElementById(id);

const state = {
  name: null,
  active: null,
  peers: new Map(),
  history: new Map(),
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
  if (!state.peers.has(name)) state.peers.set(name, { fingerprint: null, online: true, unread: 0 });
  if (!state.history.has(name)) state.history.set(name, []);
  return state.peers.get(name);
}

function record(name, entry) {
  peer(name);
  state.history.get(name).push({ time: new Date(), ...entry });
  if (name !== state.active && entry.kind === "in") state.peers.get(name).unread += 1;
}

function select(name) {
  state.active = name;
  if (name) peer(name).unread = 0;
  render();
}

function renderPeers() {
  const list = $("peer-list");
  list.replaceChildren();
  for (const [name, info] of state.peers) {
    const item = element("li", name === state.active ? "peer active" : "peer");
    const button = element("button");
    button.type = "button";
    button.append(element("span", info.online ? "dot online" : "dot", ""));
    button.append(element("span", "peer-name", name));
    if (info.unread) button.append(element("span", "badge", String(info.unread)));
    button.addEventListener("click", () => select(name));
    item.append(button);
    list.append(item);
  }
}

function renderConversation() {
  const name = state.active;
  const info = name ? state.peers.get(name) : null;
  const secured = Boolean(info && info.fingerprint);
  $("peer-name").textContent = name || "No tunnel yet";
  $("peer-hint").textContent = secured
    ? `Their fingerprint: ${info.fingerprint}. Compare it with them by voice or in person.`
    : name
      ? "Waiting for the tunnel…"
      : "Open a tunnel, then compare fingerprints with the other person.";

  const list = $("messages");
  list.replaceChildren();
  for (const entry of (name && state.history.get(name)) || []) {
    const item = element("li", `message ${entry.kind}`);
    if (entry.kind === "in" || entry.kind === "out") {
      item.append(element("span", "author", entry.kind === "in" ? name : "you"));
    }
    item.append(element("span", "text", entry.text));
    item.append(element("time", "time", entry.time.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })));
    list.append(item);
  }
  list.scrollTop = list.scrollHeight;

  for (const field of $("send-form").elements) field.disabled = !secured;
}

function render() {
  const connected = Boolean(state.name);
  $("connect-view").hidden = connected;
  $("chat-view").hidden = !connected;
  if (!connected) return;
  renderPeers();
  renderConversation();
}

function applyState(event) {
  const form = $("connect-form");
  if (!form.host.value) form.host.value = event.defaults.host || "";
  if (!form.port.value) form.port.value = event.defaults.port;
  state.name = event.name;
  $("my-name").textContent = event.name || "";
  $("my-fingerprint").textContent = event.fingerprint || "";
  for (const [name, fingerprint] of Object.entries(event.peers)) peer(name).fingerprint = fingerprint;
  for (const [name, info] of state.peers) {
    if (!(name in event.peers)) info.fingerprint = null;
  }
  if (!event.name) {
    state.peers.clear();
    state.history.clear();
    state.active = null;
  }
}

const handlers = {
  state: applyState,
  secured(event) {
    const info = peer(event.peer);
    info.fingerprint = event.fingerprint;
    info.online = true;
    if (event.changed) record(event.peer, { kind: "warning", text: `Warning: ${event.peer} has a new fingerprint.` });
    record(event.peer, { kind: "system", text: `Tunnel ready. Their fingerprint is ${event.fingerprint}.` });
    if (!state.active) state.active = event.peer;
  },
  message(event) {
    peer(event.peer).online = true;
    record(event.peer, { kind: "in", text: event.text });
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
  guard((form) => call("connect", { host: form.host.value.trim(), port: Number(form.port.value), name: form.elements.namedItem("name").value })),
);

$("open-form").addEventListener(
  "submit",
  guard(async (form) => {
    const name = form.peer.value.trim().toLowerCase();
    await call("open", { peer: name });
    peer(name);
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
    record(target, { kind: "out", text });
    form.reset();
    render();
    form.text.focus();
    try {
      await call("send", { peer: target, text });
    } catch (error) {
      record(target, { kind: "warning", text: `Not sent: ${error.message}` });
      render();
    }
  }),
);

$("burn").addEventListener(
  "click",
  guard(async () => {
    await call("burn");
    state.history.clear();
    state.peers.clear();
    state.active = null;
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

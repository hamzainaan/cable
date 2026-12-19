"use strict";

const MIN_SOCKETS = 6;
const MAX_SOCKETS = 14;
const GITHUB_USER = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderStrip(count) {
  const strip = document.getElementById("strip");
  const sockets = Math.min(Math.max(count + 1, MIN_SOCKETS), MAX_SOCKETS);
  strip.replaceChildren();
  for (let index = 0; index < sockets; index += 1) {
    strip.append(element("span", index < count ? "socket on" : "socket"));
  }
}

function since(date) {
  const parsed = new Date(`${date}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return date;
  return parsed.toLocaleDateString("en", { year: "numeric", month: "short", timeZone: "UTC" });
}

function copyButton(host) {
  const button = element("button", "copy", "Copy");
  button.type = "button";
  button.setAttribute("aria-label", `Copy ${host}`);
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(host);
      button.textContent = "Copied";
    } catch {
      button.textContent = "Select it";
    }
    setTimeout(() => (button.textContent = "Copy"), 2000);
  });
  return button;
}

function relayItem(relay) {
  const item = element("li", "relay");
  item.append(element("span", "socket on", ""));

  const address = element("div", "address");
  const host = element("code", "host", relay.host);
  address.append(host, copyButton(relay.host));
  const port = element("span", "port", `port ${relay.port}`);

  const where = element("span", "where", relay.location);

  const operator = element("span", "operator");
  if (GITHUB_USER.test(relay.operator)) {
    const link = element("a", "", relay.operator);
    link.href = `https://github.com/${relay.operator}`;
    operator.append("Run by ", link);
  } else {
    operator.textContent = `Run by ${relay.operator}`;
  }

  const listed = element("span", "since", `Listed ${since(relay.since)}`);
  const details = element("div", "details");
  details.append(where, operator, listed);
  item.append(address, port, details);
  if (relay.note) item.append(element("p", "relay-note", relay.note));
  return item;
}

function render(relays) {
  renderStrip(relays.length);
  const count = relays.length;
  document.getElementById("count").textContent =
    count === 0 ? "No relays plugged in" : `${count} ${count === 1 ? "relay" : "relays"} plugged in`;
  document.getElementById("relays").replaceChildren(...relays.map(relayItem));
  document.getElementById("empty").hidden = count > 0;
  document.getElementById("ask").hidden = count === 0;
}

async function load() {
  renderStrip(0);
  try {
    const response = await fetch("servers.json", { cache: "no-cache" });
    if (!response.ok) throw new Error(response.statusText);
    const relays = await response.json();
    render(Array.isArray(relays) ? relays : []);
  } catch {
    document.getElementById("count").textContent = "The list could not load. Try again in a moment.";
  }
}

load();

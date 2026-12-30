// Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
// Licensed under the Apache License, Version 2.0
//
// Small building blocks for the screen. Text always goes in as text, never as
// markup, so nothing that an automation reads can change the page.

export function h(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && !["list", "form", "role"].includes(key)) node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  add(node, children);
  return node;
}

export function add(node, children) {
  for (const child of [children].flat(Infinity)) {
    if (child === undefined || child === null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function fill(node, ...children) {
  node.replaceChildren();
  return add(node, children);
}

const PATHS = {
  pulse: "M3 12h4l3-7 4 14 3-7h4",
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12ZM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z",
  news: "M5 4h11v16H5zM16 9h3v9a2 2 0 0 1-2 2M8 8h5M8 12h5M8 16h3",
  page: "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6",
  table: "M4 5h16v14H4zM4 10h16M4 14.5h16M10 5v14",
  plug: "M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4",
  fork: "M6 4v5a4 4 0 0 0 4 4h4a4 4 0 0 1 4 4v3M6 13v7M15 17l3 3 3-3",
  sum: "M17 5H7l6 7-6 7h10",
  pen: "M4 20h4L19 9l-4-4L4 16zM13 7l4 4",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 7v5l3 2",
  bell: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4",
  mail: "M3 6h18v12H3zM3 7l9 7 9-7",
  chat: "M4 5h16v11H11l-5 4v-4H4z",
  list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  file: "M6 3h8l4 4v14H6zM14 3v4h4",
  hand: "M8 5l11 7-11 7z",
  link: "M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1",
  calendar: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
  home: "M4 11l8-7 8 7v9h-5v-6H9v6H4z",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.2 2.2M16.2 16.2l2.2 2.2M18.4 5.6l-2.2 2.2M7.8 16.2l-2.2 2.2",
  plus: "M12 5v14M5 12h14",
  check: "M5 12.5l4.5 4.5L19 7.5",
  cross: "M6 6l12 12M18 6L6 18",
  up: "M6 14l6-6 6 6",
  down: "M6 10l6 6 6-6",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  send: "M21 3L10 14M21 3l-7 18-4-7-7-4z",
  sound: "M4 9v6h4l5 4V5L8 9zM16.5 9a4 4 0 0 1 0 6M19 6.5a8 8 0 0 1 0 11",
  stop: "M7 7h10v10H7z",
  back: "M15 5l-7 7 7 7",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  upload: "M12 16V4M7 9l5-5 5 5M4 16v4h16v-4",
  download: "M12 4v12M7 11l5 5 5-5M4 17v3h16v-3",
  help: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.7M12 17h.01",
  print: "M7 9V4h10v5M7 17H4V9h16v8h-3M7 14h10v6H7z",
};

export function icon(name, size = 20) {
  const space = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(space, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", size);
  svg.setAttribute("height", size);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", name === "more" ? "icon dots" : "icon");
  const path = document.createElementNS(space, "path");
  path.setAttribute("d", PATHS[name] || PATHS.page);
  svg.append(path);
  return svg;
}

export class Problem extends Error {
  constructor(message, status, detail) {
    super(message);
    this.status = status;
    this.problems = detail?.problems || [];
  }
}

export async function api(path, { method = "GET", body, raw } = {}) {
  let answer;
  try {
    answer = await fetch(`/api/v1${path}`, {
      method,
      headers: {
        "X-ZQ-Request": "1",
        ...(body !== undefined && !raw ? { "Content-Type": "application/json" } : {}),
      },
      body: raw ? body : body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Problem("The app is not answering. Check that its window is still open on this computer.", 0);
  }
  if (answer.status === 204) return null;
  const data = await answer.json().catch(() => null);
  if (!answer.ok) {
    const detail = data?.detail;
    let message = typeof detail === "string" ? detail : detail?.message;
    if (Array.isArray(detail)) message = "Some of the information is not in the right form.";
    throw new Problem(message || `Something went wrong (code ${answer.status}).`, answer.status, detail);
  }
  return data;
}

export function toast(message, kind = "") {
  const note = h("div", { class: `toast ${kind}` }, message);
  const box = document.getElementById("toasts");
  box.append(note);
  while (box.children.length > 2) box.firstChild.remove();
  setTimeout(() => note.remove(), kind === "bad" ? 9000 : 4500);
}

/** Run something from a button: show it is busy, and say so if it fails. */
export function act(work) {
  return async (event) => {
    const button = event?.currentTarget;
    if (button?.disabled) return;
    if (button instanceof HTMLButtonElement) button.disabled = true;
    try {
      await work(event);
    } catch (error) {
      if (!(error instanceof Problem)) console.error(error);
      toast(error instanceof Problem ? error.message : "Something went wrong on this page.", "bad");
    } finally {
      if (button instanceof HTMLButtonElement) button.disabled = false;
    }
  };
}

export function button(label, onclick, { kind = "", symbol, title, type = "button" } = {}) {
  return h("button", { class: `button ${kind}`, onclick, title, type, "aria-label": label ? undefined : title },
    symbol && icon(symbol, 18), label && h("span", {}, label));
}

export function dialog(title, content, { wide = false } = {}) {
  const box = h("dialog", { class: wide ? "wide" : "", "aria-label": title });
  const close = () => box.close();
  add(box, [
    h("header", {}, h("h2", {}, title), button("", close, { kind: "plain round", symbol: "cross", title: "Close" })),
    h("div", { class: "dialog-body" }, typeof content === "function" ? content(close) : content),
  ]);
  box.addEventListener("close", () => box.remove());
  box.addEventListener("click", (event) => event.target === box && close());
  document.body.append(box);
  box.showModal();
  box.querySelector(".dialog-body :is(input:not([type=file]), select, textarea, [contenteditable=true])")?.focus();
  return box;
}

export function ask(title, text, yes, work, kind = "danger") {
  dialog(title, (close) => [
    h("p", {}, text),
    h("div", { class: "row end" },
      button("Keep it", close),
      button(yes, act(async () => { await work(); close(); }), { kind })),
  ]);
}

// Dates and times -------------------------------------------------------------

export function when(value) {
  if (!value) return "";
  const moment = new Date(value);
  const day = (offset) => {
    const other = new Date();
    other.setDate(other.getDate() + offset);
    return other.toDateString() === moment.toDateString();
  };
  const time = moment.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (day(0)) return `Today at ${time}`;
  if (day(-1)) return `Yesterday at ${time}`;
  if (day(1)) return `Tomorrow at ${time}`;
  const year = moment.getFullYear() === new Date().getFullYear() ? undefined : "numeric";
  return `${moment.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short", year })} at ${time}`;
}

/** The same, for the middle of a sentence. */
export const later = (value) => when(value).replace(/^(Today|Yesterday|Tomorrow)/, (word) => word.toLowerCase());

/** Write clock times inside a sentence the way this device writes them. */
export const clocks = (text) => text.replace(/\b([01]\d|2[0-3]):([0-5]\d)\b/g, (_, hour, minute) =>
  new Date(2000, 0, 1, hour, minute).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }));

export function took(ms) {
  if (ms === null || ms === undefined) return "";
  if (ms < 1000) return `${ms} ms`;
  if (ms < 60000) return `${(ms / 1000).toFixed(1)} seconds`;
  return `${Math.floor(ms / 60000)} min ${Math.round((ms % 60000) / 1000)} s`;
}

export const count = (number, one, many) => `${number} ${number === 1 ? one : many || `${one}s`}`;

// Copy, send and read aloud -----------------------------------------------------

let speaking = null;

function hush() {
  speechSynthesis.cancel();
  speaking?.();
  speaking = null;
}

/** Uses the voice built into this device. Nothing is sent to a voice service. */
function speak(text, onend) {
  hush();
  speaking = onend;
  const voices = speechSynthesis.getVoices().filter((voice) => voice.localService);
  const language = /[\u0600-\u06FF]/.test(text) ? "ar" : "en";
  const voice = voices.find((item) => item.lang.toLowerCase().startsWith(language));
  // Short pieces, because some browsers go quiet in the middle of a long text.
  const pieces = text.replace(/https?:\/\/\S+/g, "link").match(/[^.!?\n]+[.!?]*/g) || [text];
  const mine = onend;
  pieces.map((piece) => piece.trim()).filter(Boolean).forEach((piece, index, all) => {
    const words = new SpeechSynthesisUtterance(piece);
    if (voice) words.voice = voice;
    words.lang = voice?.lang || language;
    if (index === all.length - 1) words.onend = () => speaking === mine && hush();
    words.onerror = () => speaking === mine && hush();
    speechSynthesis.speak(words);
  });
}
window.addEventListener("hashchange", () => "speechSynthesis" in window && hush());

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const box = h("textarea", { value: text, class: "offscreen" });
    document.body.append(box);
    box.select();
    document.execCommand("copy");
    box.remove();
  }
  toast("Copied.");
}

/** The three things you can do with any result: copy it, send it, hear it. */
export function outputBar(title, getText, { print = false } = {}) {
  const text = () => String(typeof getText === "function" ? getText() : getText);
  const listen = button("Read aloud", () => {
    if (speaking) return hush();
    fill(listen, icon("stop", 18), h("span", {}, "Stop reading"));
    speak(`${title}.\n${text()}`, () => fill(listen, icon("sound", 18), h("span", {}, "Read aloud")));
  }, { kind: "quiet", symbol: "sound" });
  if (!("speechSynthesis" in window)) {
    listen.disabled = true;
    listen.title = "This browser has no built-in voice.";
  }
  const send = button("Send", () => {
    const body = text();
    const short = body.length > 1500 ? `${body.slice(0, 1500)}\n(shortened)` : body;
    const open = (address) => window.open(address, "_blank", "noopener");
    dialog("Send this", (close) => [
      h("p", { class: "muted" }, "It opens in the app you choose, and you press send there."),
      h("div", { class: "choices" },
        button("Email", () => {
          location.href = `mailto:?subject=${encodeURIComponent(title)}&body=${encodeURIComponent(short)}`;
          close();
        }, { symbol: "mail" }),
        button("WhatsApp", () => { open(`https://wa.me/?text=${encodeURIComponent(`${title}\n\n${short}`)}`); close(); }, { symbol: "chat" }),
        navigator.share && button("Another app", () => { navigator.share({ title, text: body }).catch(() => {}); close(); }, { symbol: "send" })),
    ]);
  }, { kind: "quiet", symbol: "send" });
  return h("div", { class: "output-bar" },
    button("Copy", () => copyText(`${title}\n\n${text()}`), { kind: "quiet", symbol: "copy" }), send, listen,
    print && button("Print", () => window.print(), { kind: "quiet", symbol: "print" }));
}

export { copyText };

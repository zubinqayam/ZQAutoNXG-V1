// Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
// Licensed under the Apache License, Version 2.0
//
// The form for one step. Results from earlier steps are shown as small tags
// inside the text, so nobody has to type or read codes.

import { act, add, api, button, dialog, fill, h, icon } from "./ui.js";

const TAG = /\{\{\s*([^{}]+?)\s*\}\}/g;

/** Everything that a step can use: the trigger, earlier steps, and the date. */
export function sourcesFor(catalogue, workflow, position) {
  const groups = [];
  const trigger = catalogue.triggers.find((item) => item.type === workflow.trigger.type);
  const started = (trigger?.outputs || []).map((item) => ({ path: `trigger.${item.key}`, label: item.label }));
  for (const item of workflow.trigger.config?.example || []) {
    if (item.name?.trim()) started.push({ path: `trigger.data.${item.name.trim()}`, label: item.name.trim() });
  }
  if (started.length) groups.push({ name: "What started it", items: started });
  workflow.steps.slice(0, position).forEach((step, index) => {
    const block = catalogue.steps.find((item) => item.type === step.type);
    if (block?.outputs?.length) {
      groups.push({
        name: `Step ${index + 1}: ${step.name || block.name}`,
        items: block.outputs.map((item) => ({ path: `${step.id}.${item.key}`, label: item.label })),
      });
    }
  });
  groups.push({ name: "Always there", items: catalogue.everywhere.map((item) => ({ path: item.key, label: item.label })) });
  return groups;
}

export function labelFor(sources, path) {
  for (const group of sources) {
    const found = group.items.find((item) => item.path === path);
    if (found) return { label: found.label, from: group.name };
  }
  return null;
}

/** Turn a stored text into plain words, for summaries. */
export function readable(value, sources) {
  if (typeof value !== "string") return value === undefined || value === null ? "" : String(value);
  return value.replace(TAG, (_, path) => `[${labelFor(sources, path)?.label || path}]`);
}

function tag(path, sources) {
  const known = labelFor(sources, path);
  return h("span", { class: `tag ${known ? "" : "lost"}`, contentEditable: "false", "data-path": path,
    title: known ? known.from : "This no longer comes from an earlier step" }, known?.label || path);
}

/** A text box in which results appear as tags. */
export function tagInput({ value, sources, multiline, placeholder, label, onchange, invalid, plain }) {
  const box = h("div", { class: `input tag-input ${multiline ? "tall" : ""}`, contentEditable: "true", role: "textbox",
    "aria-label": label, "aria-multiline": String(Boolean(multiline)), "aria-invalid": invalid ? "true" : undefined,
    "data-placeholder": placeholder || "", dir: "auto", spellcheck: true });
  const write = (text) => {
    fill(box);
    let last = 0;
    for (const match of text.matchAll(TAG)) {
      add(box, [text.slice(last, match.index), tag(match[1], sources)]);
      last = match.index + match[0].length;
    }
    add(box, [text.slice(last)]);
  };
  const read = (node = box) => {
    let text = "";
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) text += child.data;
      else if (child.dataset?.path) text += `{{${child.dataset.path}}}`;
      else if (child.nodeName === "BR") text += "\n";
      else text += (text && !text.endsWith("\n") ? "\n" : "") + read(child);
    }
    return text;
  };
  const report = () => {
    const text = read().replace(/\u00a0/g, " ");
    const clean = multiline ? text.replace(/\n$/, "") : text.replace(/\n/g, " ");
    box.classList.toggle("empty", !clean);
    onchange(clean);
  };
  write(value === undefined || value === null ? "" : String(value));
  box.classList.toggle("empty", !box.childNodes.length || !read());
  box.addEventListener("input", report);
  box.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    if (multiline) document.execCommand("insertText", false, "\n");
  });
  box.addEventListener("paste", (event) => {
    event.preventDefault();
    const text = event.clipboardData.getData("text/plain");
    document.execCommand("insertText", false, multiline ? text : text.replace(/\s*\n\s*/g, " "));
  });
  let place = null;
  box.addEventListener("blur", () => {
    const picked = getSelection();
    if (picked.rangeCount && box.contains(picked.anchorNode)) place = picked.getRangeAt(0).cloneRange();
  });
  const insert = (path) => {
    const piece = tag(path, sources);
    if (place && box.contains(place.startContainer)) {
      place.deleteContents();
      place.insertNode(piece);
    } else box.append(piece);
    const after = document.createTextNode(multiline ? " " : "");
    piece.after(after);
    place = document.createRange();
    place.setStartAfter(after);
    report();
  };
  const usable = sources.filter((group) => group.items.length);
  if (plain || !usable.length) return h("div", { class: "tag-field" }, box);
  const pick = button("Use a result", () => {
    dialog("Use a result here", (close) => usable.map((group) => h("section", { class: "source-group" },
      h("h3", {}, group.name),
      h("div", { class: "choices tight" }, group.items.map((item) =>
        h("button", { type: "button", class: "tag pickable", onclick: () => { close(); insert(item.path); } }, item.label))))));
  }, { kind: "quiet small", symbol: "plus" });
  return h("div", { class: "tag-field" }, box, pick);
}

const DAYS = [["sun", "Sun"], ["mon", "Mon"], ["tue", "Tue"], ["wed", "Wed"], ["thu", "Thu"], ["fri", "Fri"], ["sat", "Sat"]];

function pairs({ value, sources, onchange, example, label }) {
  const rows = (value?.length ? value : [{ name: "", value: "" }]).map((item) => ({ ...item }));
  const box = h("div", { class: "pairs", role: "group", "aria-label": label });
  const draw = () => {
    fill(box, rows.map((row, index) => h("div", { class: "pair" },
      h("input", { class: "input", value: row.name || "", placeholder: "Name", "aria-label": "Name", dir: "auto",
        oninput: (event) => { row.name = event.target.value; onchange(rows); } }),
      example
        ? h("input", { class: "input", value: row.value ?? "", placeholder: "Example", "aria-label": "Example", dir: "auto",
            oninput: (event) => { row.value = event.target.value; onchange(rows); } })
        : tagInput({ value: row.value, sources, label: `Value for ${row.name || "this column"}`,
            onchange: (text) => { row.value = text; onchange(rows); } }),
      button("", () => { rows.splice(index, 1); onchange(rows); draw(); }, { kind: "plain round", symbol: "cross", title: "Remove this row" }))),
      button("Add a row", () => { rows.push({ name: "", value: "" }); draw(); }, { kind: "quiet small", symbol: "plus" }));
  };
  draw();
  return box;
}

let files = null;
let lists = null;
export function forgetChoices() { files = lists = null; }

/** One setting. `set` stores its value, and `redraw` is for settings that show others. */
export function field(item, config, { sources, set, redraw, problem, plain }) {
  const value = config[item.key] ?? item.default ?? "";
  const id = `f${Math.random().toString(36).slice(2)}`;
  const common = { id, class: "input", "aria-invalid": problem ? "true" : undefined, "aria-describedby": problem ? `${id}-p` : undefined };
  let control;
  if (item.kind === "choice") {
    control = h("select", { ...common, onchange: (event) => { set(item.key, event.target.value); redraw(); } },
      item.options.map((option) => h("option", { value: option.value, selected: option.value === String(value) }, option.label)));
  } else if (item.kind === "yesno") {
    return h("label", { class: "tick" },
      h("input", { type: "checkbox", checked: config[item.key] ?? item.default ?? false, onchange: (event) => set(item.key, event.target.checked) }),
      h("span", {}, item.label));
  } else if (item.kind === "days") {
    const chosen = new Set(Array.isArray(value) ? value : []);
    control = h("div", { class: "days", role: "group", "aria-label": item.label }, DAYS.map(([key, name]) =>
      h("button", { type: "button", class: "day", "aria-pressed": String(chosen.has(key)), onclick: (event) => {
        chosen.has(key) ? chosen.delete(key) : chosen.add(key);
        event.currentTarget.setAttribute("aria-pressed", String(chosen.has(key)));
        set(item.key, DAYS.map(([day]) => day).filter((day) => chosen.has(day)));
      } }, name)));
  } else if (item.kind === "time") {
    control = h("input", { ...common, type: "time", value, onchange: (event) => set(item.key, event.target.value) });
  } else if (item.kind === "number" && !String(value).includes("{{")) {
    control = h("input", { ...common, type: "number", min: 0, step: "any", value, oninput: (event) => set(item.key, event.target.value === "" ? "" : Number(event.target.value)) });
  } else if (item.kind === "pairs") {
    control = pairs({ value: Array.isArray(value) ? value : [], sources, label: item.label, example: item.key === "example", onchange: (rows) => set(item.key, rows) });
  } else if (item.kind === "file") {
    const made = sources.flatMap((group) => group.items.filter((entry) => /\.file$/.test(entry.path))
      .map((entry) => ({ value: `{{${entry.path}}}`, label: `${entry.label} (${group.name.toLowerCase()})` })));
    const picker = h("select", { ...common, onchange: (event) => set(item.key, event.target.value) });
    const draw = () => {
      const names = files.map((file) => ({ value: file.name, label: file.name }));
      const all = [{ value: "", label: files.length || made.length ? "Choose a file" : "No files yet. Add one first." }, ...made, ...names];
      if (value && !all.some((option) => option.value === value)) all.push({ value, label: `${value} (not found)` });
      fill(picker, all.map((option) => h("option", { value: option.value, selected: option.value === value }, option.label)));
    };
    if (files) draw();
    else act(async () => { files = (await api("/files")).files; draw(); })();
    const input = h("input", { type: "file", class: "offscreen", tabIndex: -1, "aria-hidden": "true", onchange: act(async () => {
      const file = input.files[0];
      if (!file) return;
      await api(`/files/${encodeURIComponent(file.name)}`, { method: "PUT", body: file, raw: true });
      files = (await api("/files")).files;
      set(item.key, file.name);
      redraw();
    }) });
    control = h("div", { class: "with-button" }, picker, input, button("Add a file", () => input.click(), { kind: "quiet small", symbol: "upload" }));
  } else if (item.kind === "list") {
    const choices = h("datalist", { id: `${id}-l` });
    control = h("div", {}, h("input", { ...common, value, placeholder: item.placeholder || "", dir: "auto", list: `${id}-l`,
      oninput: (event) => set(item.key, event.target.value) }), choices);
    act(async () => {
      lists ||= await api("/lists");
      fill(choices, lists.map((entry) => h("option", { value: entry.name })));
    })();
  } else if (item.kind === "url" && item.secret) {
    control = h("input", { ...common, type: "password", value, autocomplete: "off", placeholder: item.placeholder || "", oninput: (event) => set(item.key, event.target.value.trim()) });
  } else {
    control = tagInput({ value, sources, multiline: item.kind === "longtext", placeholder: item.placeholder, label: item.label, invalid: problem,
      plain: plain || (item.kind === "url" && sources.length < 2), onchange: (text) => set(item.key, text) });
  }
  return h("div", { class: `field ${problem ? "wrong" : ""}`, "data-field": item.key },
    h(control.matches?.("input,select") ? "label" : "div", { class: "label", htmlFor: id }, item.label, !item.required && !["choice", "number"].includes(item.kind) && h("span", { class: "muted" }, " (if you like)")),
    control,
    item.help && h("p", { class: "help" }, item.help),
    problem && h("p", { class: "problem", id: `${id}-p` }, problem));
}

export function applies(item, config, fields) {
  return Object.entries(item.show_if || {}).every(([key, wanted]) => {
    const other = fields.find((entry) => entry.key === key);
    return wanted.includes(String(config[key] ?? other?.default ?? ""));
  });
}

/** All settings of one block, with the rarely needed ones folded away. */
export function form(block, config, { sources, onchange, problems = [], extra }) {
  const box = h("div", { class: "form" });
  const draw = () => {
    const open = box.querySelector("details")?.open;
    const tools = {
      sources,
      set: (key, value) => { config[key] = value; onchange(); },
      redraw: draw,
    };
    const shown = (block.fields || []).filter((item) => applies(item, config, block.fields));
    const make = (item) => field(item, config, { ...tools, problem: problems.find((entry) => entry.field === item.key)?.message });
    const more = shown.filter((item) => item.more);
    fill(box, shown.filter((item) => !item.more).map(make),
      (more.length || extra) && h("details", { open: open || more.some((item) => problems.some((entry) => entry.field === item.key)) },
        h("summary", {}, "More options"), more.map(make), extra?.()));
  };
  draw();
  return box;
}

/** Choose what the next step does. */
export function pickBlock(catalogue, onpick) {
  const groups = [...new Set(catalogue.steps.map((item) => item.group))];
  dialog("What should happen next?", (close) => groups.map((group) => h("section", { class: "source-group" },
    h("h3", {}, group),
    h("div", { class: "blocks" }, catalogue.steps.filter((item) => item.group === group).map((item) =>
      h("button", { type: "button", class: "block", onclick: () => { close(); onpick(item); } },
        h("span", { class: "bead" }, icon(item.icon)),
        h("span", {}, h("strong", {}, item.name), h("span", { class: "muted" }, item.says))))))), { wide: true });
}

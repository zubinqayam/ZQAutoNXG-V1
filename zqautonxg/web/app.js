// Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
// Licensed under the Apache License, Version 2.0

import { act, add, api, ask, button, clocks, copyText, count, dialog, fill, h, icon, later, outputBar, Problem, toast, took, when } from "./ui.js";
import { applies, forgetChoices, form, field, pickBlock, readable, sourcesFor } from "./editor.js";

const root = document.getElementById("app");
const version = document.querySelector('meta[name="app-version"]').content;
let catalogue = null;
let overview = null;
let main = null;
let leave = null; // asked before leaving a page with unsaved work
let timer = null;
let visit = 0;

const RESULT = {
  running: ["Running", "busy"], success: ["Finished", "done"], partial: ["Finished with a problem", "wait"],
  stopped: ["Nothing to do", "calm"], failed: ["Did not finish", "bad"], cancelled: ["You stopped it", "calm"],
  interrupted: ["Cut off", "wait"],
};
const STEP = {
  waiting: ["Waiting", "calm"], running: ["Working", "busy"], done: ["Done", "done"], practice: ["Practice", "calm"],
  stopped: ["Stopped here", "calm"], failed: ["Problem", "bad"], skipped: ["Not reached", "calm"],
};
const pill = ([words, kind]) => h("span", { class: `pill ${kind}` }, words);
const go = (path) => { location.hash = `#/${path}`; };
const link = (path, ...children) => h("a", { href: `#/${path}` }, ...children);
const blockOf = (type) => catalogue.steps.find((item) => item.type === type) || { name: "Unknown step", icon: "help", fields: [], outputs: [] };
const triggerOf = (type) => catalogue.triggers.find((item) => item.type === type) || catalogue.triggers[0];

// The frame ----------------------------------------------------------------------

const PLACES = [["", "Home"], ["inbox", "Inbox"], ["lists", "Lists"], ["files", "Files"], ["activity", "Activity"], ["settings", "Settings"]];

function frame() {
  main = h("main", { id: "main", tabIndex: -1 });
  const links = PLACES.map(([path, name]) => h("a", { href: `#/${path}`, "data-place": path }, name,
    path === "inbox" && h("span", { class: "badge", id: "unread", hidden: true })));
  fill(root, h("header", { class: "top" },
    h("a", { class: "brand", href: "#/" }, h("img", { src: "/ui/icon.svg", alt: "", width: 32, height: 32 }), "ZQAutoNXG"),
    h("nav", { class: "bar", "aria-label": "Main" }, links),
    h("a", { class: "button strong", href: "#/new" }, icon("plus", 18), h("span", {}, "New automation"))),
  main, h("footer", {}, `ZQAutoNXG ${version}. Powered by ZQ AI LOGIC™. `, link("help", "Help")));
}

function mark(place) {
  for (const item of document.querySelectorAll("[data-place]")) {
    if (item.dataset.place === place) {
      item.setAttribute("aria-current", "page");
      const bar = item.parentElement;
      if (bar.scrollWidth > bar.clientWidth) bar.scrollLeft = item.offsetLeft - bar.offsetLeft - (bar.clientWidth - item.offsetWidth) / 2;
    }
    else item.removeAttribute("aria-current");
  }
}

function heading(title, text, ...tools) {
  document.title = `${title}: ZQAutoNXG`;
  return h("div", { class: "heading" }, h("div", {}, h("h1", {}, title), text && h("p", { class: "lead" }, text)), h("div", { class: "row" }, tools));
}

const empty = (symbol, title, text, ...tools) => h("div", { class: "empty" }, h("span", { class: "bead big" }, icon(symbol, 26)), h("h2", {}, title), h("p", {}, text), h("div", { class: "row" }, tools));

let known = null;
async function refresh() {
  overview = await api("/overview");
  const badge = document.getElementById("unread");
  if (badge) {
    badge.hidden = !overview.unread;
    badge.textContent = overview.unread;
    badge.setAttribute("aria-label", `${overview.unread} new`);
  }
  if (known !== null && overview.unread > known) {
    const [latest] = await api("/inbox");
    toast(latest.title);
    if (localStorage.getItem("popups") === "yes" && "Notification" in window && Notification.permission === "granted") {
      new Notification(latest.title, { body: latest.body.slice(0, 200), icon: "/ui/icon.svg" });
    }
  }
  known = overview.unread;
}

/** Repeat while this page is open. Stops by itself when the person moves on. */
function keep(work, pause) {
  const mine = visit;
  const next = async () => {
    if (mine !== visit) return;
    try { await work(); } catch (error) { if (!(error instanceof Problem)) console.error(error); }
    if (mine === visit) timer = setTimeout(next, pause);
  };
  timer = setTimeout(next, pause);
}

/** The line of beads that shows what an automation does, in order. */
function thread(workflow) {
  const beads = [triggerOf(workflow.trigger.type), ...workflow.steps.map((step) => blockOf(step.type))];
  const shown = beads.length > 7 ? [...beads.slice(0, 6), { icon: "more", name: `${beads.length - 6} more` }] : beads;
  return h("span", { class: `thread ${workflow.status === "on" ? "live" : ""}`, role: "img", "aria-label": beads.map((item) => item.name).join(", then ") },
    shown.map((item) => h("span", { class: "bead", title: item.name }, icon(item.icon, 16))));
}

function switchFor(workflow, after) {
  const on = workflow.status === "on";
  const box = h("button", { type: "button", class: "switch", role: "switch", "aria-checked": String(on), "aria-label": `${workflow.name}: ${on ? "on" : "off"}` });
  box.addEventListener("click", act(async () => {
    try {
      const changed = await api(`/workflows/${workflow.id}/${on ? "off" : "on"}`, { method: "POST" });
      toast(changed.status === "on" ? (changed.next_run ? `On. It runs next ${later(changed.next_run)}.` : "On.") : "Off.");
      await after(changed);
    } catch (error) {
      toast(error.message, "bad");
      if (error.problems?.length && !location.hash.includes(workflow.id)) go(`a/${workflow.id}`);
    }
  }));
  return h("span", { class: "switch-box" }, box, h("span", { class: "muted", "aria-hidden": "true" }, on ? "On" : "Off"));
}

// Home -------------------------------------------------------------------------------

function askBox() {
  const input = h("input", { class: "input large", id: "wish", dir: "auto", autocomplete: "off", placeholder: "Remind me to pay the rent every month on the 25th" });
  const found = h("div", { "aria-live": "polite" });
  const find = act(async (event) => {
    event?.preventDefault?.();
    if (!input.value.trim()) { input.focus(); return; }
    const { match } = await api("/suggest", { method: "POST", body: { text: input.value } });
    if (match) { fill(found); setUp(match); return; }
    fill(found, h("p", { class: "note" }, "None of the ready-made automations fits those words. Pick one below, or ",
      link("new", "build your own"), "."));
  });
  return h("form", { class: "ask", onsubmit: find },
    h("label", { htmlFor: "wish" }, "What would you like done for you?"),
    h("div", { class: "ask-row" }, input, button("Set it up", null, { kind: "strong", type: "submit" })),
    h("p", { class: "help" }, "Your words are matched to a ready-made automation on this computer. No AI service is used."), found);
}

function recipeCards(list) {
  return h("ul", { class: "recipes" }, list.map((recipe) => h("li", {},
    h("button", { type: "button", class: "recipe", onclick: () => setUp(structuredClone(recipe)) },
      h("span", { class: "bead" }, icon(recipe.icon)),
      h("span", {}, h("strong", {}, recipe.name), h("span", { class: "muted" }, recipe.for))))));
}

/** One short form, with the ready-made settings already filled in. */
function setUp(recipe) {
  const workflow = { name: recipe.name, description: recipe.description, trigger: recipe.trigger, steps: recipe.steps };
  const trigger = triggerOf(recipe.trigger.type);
  let problems = [];
  const body = h("div", { class: "form" });
  const draw = () => {
    fill(body, h("p", { class: "reason" }, recipe.description),
      recipe.ask.map((wanted) => {
        const step = workflow.steps.find((item) => item.id === wanted.step);
        const item = step && blockOf(step.type).fields.find((entry) => entry.key === wanted.field);
        if (!item) return null;
        const problem = problems.find((entry) => entry.step === step.id && entry.field === item.key)?.message;
        return field({ ...item, label: wanted.label, required: true }, step.config, {
          sources: sourcesFor(catalogue, workflow, workflow.steps.indexOf(step)),
          set: (key, value) => { step.config[key] = value; }, redraw: draw, problem, plain: true });
      }),
      trigger.type === "schedule" && h("fieldset", {}, h("legend", {}, "When"),
        form({ fields: trigger.fields.map((item) => ({ ...item, more: item.key === "catch_up" })) }, workflow.trigger.config, { sources: [], onchange: () => {}, problems: problems.filter((entry) => entry.step === "trigger") })),
      problems.length > 0 && h("p", { class: "problem", role: "alert" }, "Fill in what is marked, then try again."));
  };
  draw();
  const save = async (close, activate) => {
    const made = await api("/workflows", { method: "POST", body: workflow });
    if (made.problems.length) {
      await api(`/workflows/${made.id}`, { method: "DELETE" });
      problems = made.problems;
      draw();
      body.querySelector('[aria-invalid="true"]')?.focus();
      return;
    }
    if (activate && made.trigger.type !== "manual") await api(`/workflows/${made.id}/on`, { method: "POST" });
    close();
    toast(activate ? "It is set up and turned on." : "Saved. It is off until you turn it on.");
    go(`a/${made.id}`);
  };
  dialog(recipe.name, (close) => [body, h("div", { class: "row end" },
    button("Save and change it myself", act(() => save(close, false))),
    button("Turn it on", act(() => save(close, true)), { kind: "strong" }))]);
}

async function home() {
  const [flows] = await Promise.all([api("/workflows"), refresh()]);
  const rows = h("ul", { class: "flows" });
  const facts = h("div", {});
  const draw = (list) => {
    fill(rows, list.map((flow) => h("li", { class: "flow" }, thread(flow),
      h("div", { class: "flow-words" }, link(`a/${flow.id}`, flow.name),
        h("span", { class: "muted" }, clocks(flow.when), flow.next_run && `. Next: ${later(flow.next_run)}`)),
      h("div", { class: "flow-last" }, flow.problems.length ? pill(["Needs a detail", "wait"]) : flow.running ? pill(RESULT.running)
        : flow.last_run ? [pill(RESULT[flow.last_run.status]), h("span", { class: "muted" }, when(flow.last_run.started_at))] : h("span", { class: "muted" }, "Has not run yet")),
      flow.trigger.type === "manual"
        ? button("Run", act(async () => { const run = await api(`/workflows/${flow.id}/run`, { method: "POST", body: {} }); go(`run/${run.id}`); }), { symbol: "hand", title: `Run ${flow.name}` })
        : switchFor(flow, async () => draw(await api("/workflows"))))));
    const day = overview.today;
    const bad = day.failed || 0;
    const good = Object.entries(day).reduce((sum, [key, value]) => (["failed", "running"].includes(key) ? sum : sum + value), 0);
    fill(facts, h("p", { class: "today" }, h("span", { class: bad || !overview.clock_running ? "bad" : "" },
      !overview.clock_running ? "Automations are not starting by themselves right now. Close the app and open it again."
        : bad ? `${count(bad, "run")} did not finish today. ` : good ? `${count(good, "run")} today, all without a problem. ` : "Nothing has run yet today. "),
      overview.clock_running && overview.coming[0] && `Next is ${overview.coming[0].name}, ${later(overview.coming[0].at)}.`));
  };
  const words = () => [facts.textContent, ...flows.map((flow) => `${flow.name}. ${clocks(flow.when)}. ${flow.status === "on" ? "On" : "Off"}. ${flow.last_run ? `Last run: ${RESULT[flow.last_run.status][0]}, ${when(flow.last_run.started_at)}.` : "Has not run yet."}`)].join("\n");
  document.title = "ZQAutoNXG";
  fill(main, h("h1", { class: "offscreen" }, "Home"), askBox(),
    flows.length > 0 && h("section", { class: "card" }, h("div", { class: "card-top" }, h("h2", {}, "Your automations"), outputBar("Your automations", words)), facts, rows),
    h("section", {}, h("h2", {}, flows.length ? "Ready-made automations" : "Or start with one of these"), recipeCards(catalogue.recipes)));
  draw(flows);
  keep(async () => { await refresh(); flows.splice(0, flows.length, ...await api("/workflows")); if (!main.contains(document.activeElement) || !document.activeElement.closest(".flows")) draw(flows); }, 5000);
}

function fresh() {
  const open = h("input", { type: "file", accept: ".json", class: "offscreen", tabIndex: -1, "aria-hidden": "true", onchange: act(async () => {
    const file = open.files[0];
    open.value = "";
    let shared;
    try { shared = JSON.parse(await file.text()); } catch { throw new Problem("That is not an automation file."); }
    if (shared?.zqautonxg !== 1 || !Array.isArray(shared.steps)) throw new Problem("That is not an automation file.");
    const { name, description, trigger, steps } = shared;
    const made = await api("/workflows", { method: "POST", body: { name, description, trigger, steps } });
    toast("Opened. It is off, so you can look through it first.");
    go(`a/${made.id}`);
  }) });
  fill(main, heading("New automation", "Take a ready-made one and change it, or build your own step by step.",
    open, button("Open a shared file", () => open.click(), { symbol: "upload" }),
    button("Build your own", act(async () => {
      const made = await api("/workflows", { method: "POST", body: { name: "My automation" } });
      go(`a/${made.id}`);
    }), { kind: "strong", symbol: "plus" })), recipeCards(catalogue.recipes));
}

// One automation -----------------------------------------------------------------------

function newId(steps) {
  let number = steps.length + 1;
  while (steps.some((step) => step.id === `step${number}`)) number += 1;
  return `step${number}`;
}

async function automation(id) {
  let saved = await api(`/workflows/${id}`);
  let work = structuredClone(saved);
  let problems = saved.problems;
  let open = problems.find((item) => work.steps.some((step) => step.id === item.step))?.step || null;
  const page = h("div", { class: "stack" });
  const saveBar = h("div", { class: "save-bar", hidden: true, role: "region", "aria-label": "Unsaved changes" });
  const dirty = () => JSON.stringify([work.name, work.description, work.trigger, work.steps]) !== JSON.stringify([saved.name, saved.description, saved.trigger, saved.steps]);
  const changed = () => {
    saveBar.hidden = !dirty();
    leave = dirty() ? "Your changes to this automation are not saved." : null;
  };
  const accept = (fresh) => { saved = fresh; work = structuredClone(fresh); problems = fresh.problems; changed(); };
  const save = async () => {
    if (!dirty()) return true;
    const wasOn = saved.status === "on";
    const { name, description, trigger, steps } = work;
    if (!name.trim()) throw new Problem("Give the automation a name.");
    accept(await api(`/workflows/${id}`, { method: "PUT", body: { name, description, trigger, steps } }));
    if (wasOn && saved.status !== "on") toast("Saved, and turned off because it still needs a detail.", "bad");
    else toast("Saved.");
    open = problems.find((item) => work.steps.some((step) => step.id === item.step))?.step || open;
    draw();
    return true;
  };
  fill(saveBar, h("span", {}, "You have changes that are not saved."),
    button("Undo", () => { accept(saved); draw(); }), button("Save", act(save), { kind: "strong" }));
  const run = (practice) => act(async () => {
    await save();
    if (problems.length) { toast(problems[0].message, "bad"); draw(); return; }
    const made = await api(`/workflows/${id}/run`, { method: "POST", body: { practice } });
    go(`run/${made.id}`);
  });

  const summary = (block, config, sources) => (block.fields || [])
    .filter((item) => applies(item, config, block.fields) && !item.secret && !["yesno", "pairs", "days", "number"].includes(item.kind))
    .map((item) => {
      const value = config[item.key] ?? (item.kind === "choice" ? item.default : undefined);
      return item.kind === "choice" ? item.options.find((option) => option.value === value)?.label : readable(value, sources);
    }).filter(Boolean).slice(0, 3).join(", ");

  const stepCard = (step, index) => {
    const block = blockOf(step.type);
    const sources = sourcesFor(catalogue, work, index);
    const wrong = problems.filter((item) => item.step === step.id);
    const isOpen = open === step.id;
    const move = (by) => { work.steps.splice(index, 1); work.steps.splice(index + by, 0, step); changed(); draw(); };
    const body = isOpen && h("div", { class: "step-body" },
      wrong.filter((item) => !item.field || item.field === "type").map((item) => h("p", { class: "problem" }, item.message)),
      form(block, step.config, { sources, onchange: changed, problems: wrong, extra: () => [
        field({ key: "name", label: "Your own name for this step", kind: "text" }, step, { sources: [], set: (_, value) => { step.name = value; changed(); }, redraw: () => {} }),
        field({ key: "retries", label: "If it does not work, try again", kind: "choice", required: true, options: [["0", "Do not try again"], ["1", "Once"], ["2", "2 times"], ["3", "3 times"], ["5", "5 times"]].map(([value, label]) => ({ value, label })) },
          step, { sources: [], set: (_, value) => { step.retries = Number(value); changed(); }, redraw: () => {} }),
        field({ key: "on_error", label: "If it still does not work", kind: "choice", required: true, options: [{ value: "stop", label: "Stop the automation" }, { value: "continue", label: "Carry on with the next step" }] },
          step, { sources: [], set: (_, value) => { step.on_error = value; changed(); }, redraw: () => {} })] }),
      h("div", { class: "row" },
        index > 0 && button("Move up", () => move(-1), { kind: "quiet small", symbol: "up" }),
        index < work.steps.length - 1 && button("Move down", () => move(1), { kind: "quiet small", symbol: "down" }),
        button("Remove", () => { work.steps.splice(index, 1); changed(); draw(); }, { kind: "quiet small bad", symbol: "trash" })));
    return h("li", { class: `step ${isOpen ? "open" : ""} ${wrong.length ? "wrong" : ""}` }, h("span", { class: "bead" }, icon(block.icon)),
      h("div", { class: "step-card" },
        h("button", { type: "button", class: "step-top", "aria-expanded": String(isOpen), onclick: () => { open = isOpen ? null : step.id; draw(); } },
          h("span", {}, h("strong", {}, step.name || block.name), !isOpen && h("span", { class: "muted" }, summary(block, step.config, sources) || block.says)),
          wrong.length > 0 && !isOpen && pill(["Needs a detail", "wait"]), icon(isOpen ? "up" : "down", 18)), body));
  };
  const adder = (index, first) => h("li", { class: "adder" }, button(first ? "Add the first step" : "Add a step", () => pickBlock(catalogue, (block) => {
    const step = { id: newId(work.steps), type: block.type, name: "", config: {}, retries: 0, on_error: "stop" };
    for (const item of block.fields) if (item.default !== undefined) step.config[item.key] = structuredClone(item.default);
    work.steps.splice(index, 0, step);
    open = step.id;
    changed();
    draw();
  }), { kind: first ? "strong" : "quiet small", symbol: "plus" }));

  const startCard = () => {
    const trigger = triggerOf(work.trigger.type);
    const isOpen = open === "trigger";
    const wrong = problems.filter((item) => item.step === "trigger");
    const hook = saved.trigger.type === "incoming" && work.trigger.type === "incoming" && `${location.origin}${saved.hook_path}`;
    return h("li", { class: `step start ${isOpen ? "open" : ""}` }, h("span", { class: "bead" }, icon(trigger.icon)), h("div", { class: "step-card" },
      h("button", { type: "button", class: "step-top", "aria-expanded": String(isOpen), onclick: () => { open = isOpen ? null : "trigger"; draw(); } },
        h("span", {}, h("strong", {}, dirty() ? trigger.name : clocks(saved.when)), h("span", { class: "muted" }, "What starts it")), icon(isOpen ? "up" : "down", 18)),
      isOpen && h("div", { class: "step-body" },
        h("div", { class: "blocks" }, catalogue.triggers.map((item) => h("button", { type: "button", class: "block", "aria-pressed": String(item.type === trigger.type), onclick: () => {
          if (item.type === trigger.type) return;
          const config = {};
          for (const entry of item.fields) if (entry.default !== undefined) config[entry.key] = structuredClone(entry.default);
          work.trigger = { type: item.type, config };
          changed();
          draw();
        } }, h("span", { class: "bead" }, icon(item.icon)), h("span", {}, h("strong", {}, item.name), h("span", { class: "muted" }, item.says))))),
        form(trigger, work.trigger.config, { sources: [], onchange: changed, problems: wrong })),
      hook && h("div", { class: "hook" }, h("p", {}, "Send forms or data to this private link. Anyone who has it can start this automation."),
        h("div", { class: "with-button" }, h("input", { class: "input", readOnly: true, value: hook, "aria-label": "Private link" }), button("Copy the link", () => copyText(hook), { symbol: "copy" })),
        /localhost|127\.0\.0\.1/.test(location.hostname) && h("p", { class: "help" }, "This link works from programs on this computer. For a website to reach it, the app has to run where the website can find it. ", link("help", "How that works")))));
  };

  const history = h("section", { class: "card" });
  const drawHistory = async () => {
    const runs = await api(`/runs?workflow_id=${id}&limit=20`);
    fill(history, h("h2", {}, "What happened"), runs.length ? h("ul", { class: "runs" }, runs.map((item) => h("li", {},
      link(`run/${item.id}`, when(item.started_at)), pill(RESULT[item.status]), item.practice && h("span", { class: "muted" }, "Practice run"),
      h("p", { class: "muted" }, item.summary)))) : h("p", { class: "muted" }, "It has not run yet. Try a practice run: it shows what would happen, without sending or saving anything."));
  };

  const draw = () => {
    const title = h("input", { class: "title-input", value: work.name, "aria-label": "Name of this automation", dir: "auto", maxLength: 120, oninput: (event) => { work.name = event.target.value; changed(); } });
        fill(page, h("div", { class: "heading" }, h("div", { class: "grow" }, h("a", { class: "back", href: "#/" }, icon("back", 16), "Home"), title,
      h("textarea", { class: "about", rows: 2, value: work.description, placeholder: "What is it for?", "aria-label": "What is it for?", dir: "auto", oninput: (event) => { work.description = event.target.value; changed(); } })),
      h("div", { class: "row" }, saved.trigger.type !== "manual" && switchFor(saved, async (fresh) => { saved.status = fresh.status; saved.next_run = fresh.next_run; work.status = fresh.status; draw(); }),
        button("Practice run", run(true), { symbol: "eye", title: "Shows what would happen, without sending or saving anything" }),
        button("Run now", run(false), { kind: "strong", symbol: "hand" }),
        button("", () => more(), { kind: "round", symbol: "more", title: "More" }))),
      saved.status === "on" && saved.next_run && h("p", { class: "reason" }, `On. It runs next ${later(saved.next_run)}.`),
      h("div", { class: "two" }, h("section", {}, h("ol", { class: "steps" }, startCard(), work.steps.map(stepCard), adder(work.steps.length, !work.steps.length)),
        !work.steps.length && h("p", { class: "note" }, "It needs at least one step before it can run.")), history));
    changed();
  };

  const more = () => dialog("More", (close) => h("div", { class: "choices" },
    button("Make a copy", act(async () => { const copy = await api(`/workflows/${id}/copy`, { method: "POST" }); close(); go(`a/${copy.id}`); }), { symbol: "copy" }),
    h("a", { class: "button", href: `/api/v1/workflows/${id}/export`, download: `${saved.name}.json`, onclick: () => setTimeout(close) }, icon("download", 18), h("span", {}, "Save as a file to share")),
    button("Earlier versions", act(async () => {
      const versions = await api(`/workflows/${id}/versions`);
      close();
      dialog("Earlier versions", (shut) => versions.length ? h("ul", { class: "runs" }, versions.map((item) => h("li", {}, h("strong", {}, when(item.saved_at)), h("span", { class: "muted" }, `${item.name}, ${count(item.steps, "step")}`),
        button("Bring back", act(async () => { accept(await api(`/workflows/${id}/versions/${item.id}/restore`, { method: "POST" })); shut(); open = null; draw(); toast("That version is back."); }), { kind: "small" })))) : h("p", {}, "Each time you save a change, the version before it is kept here."));
    }), { symbol: "clock" }),
    button("Delete", () => { close(); ask(`Delete '${saved.name}'?`, "The automation and its history go for good. Saved lists and files stay.", "Delete it", async () => {
      await api(`/workflows/${id}`, { method: "DELETE" });
      leave = null;
      toast("Deleted.");
      go("");
    }); }, { kind: "bad", symbol: "trash" })));

  document.title = `${saved.name}: ZQAutoNXG`;
  fill(main, page, saveBar);
  draw();
  await drawHistory();
  keep(drawHistory, 5000);
}

// One run -------------------------------------------------------------------------------

function shownValue(value) {
  if (value === null || value === undefined || value === "") return "";
  if (value === true) return "Yes";
  if (value === false) return "No";
  if (Array.isArray(value)) return value.map((item) => `- ${typeof item === "object" && item ? Object.entries(item).filter(([, part]) => part !== "" && part !== null).map(([key, part]) => `${key}: ${shownValue(part)}`).join(", ") : shownValue(item)}`).join("\n");
  if (typeof value === "object") return Object.entries(value).map(([key, part]) => `${key}: ${shownValue(part)}`).join("\n");
  return String(value);
}

function stepWords(step) {
  const block = blockOf(step.type);
  const lines = [];
  if (step.error) lines.push(step.error);
  if (step.note) lines.push(step.note);
  if (step.output?.would) lines.push(`In a real run it would: ${step.output.would}`);
  const seen = new Set();
  for (const item of block.outputs || []) {
    const text = shownValue(step.output?.[item.key]);
    if (!text || seen.has(text) || (item.key === "rows" || item.key === "items")) continue;
    seen.add(text);
    lines.push(`${item.label}${item.label.endsWith("?") ? "" : ":"} ${text.includes("\n") ? "\n" : ""}${text}`);
  }
  return lines;
}

async function runPage(id) {
  const top = h("div", {});
  const list = h("ol", { class: "steps report" });
  let run = null;
  const words = () => [`${RESULT[run.status][0]}. ${run.summary}`, `Started ${when(run.started_at)} by ${run.started_by}.${run.duration_ms === null ? "" : ` It took ${took(run.duration_ms)}.`}`,
    ...run.steps.map((step, index) => `${index + 1}. ${step.name}: ${STEP[step.status][0]}\n${stepWords(step).join("\n")}`.trim())].join("\n\n");
  const draw = async () => {
    run = await api(`/runs/${id}`);
    const flowExists = await api(`/workflows/${run.workflow_id}`).then(() => true, () => false);
    document.title = `${RESULT[run.status][0]}: ${run.workflow_name}`;
    const live = run.status === "running";
    fill(top, h("div", { class: "heading" }, h("div", {}, flowExists && h("a", { class: "back", href: `#/a/${run.workflow_id}` }, icon("back", 16), "Back to the automation"),
      h("h1", {}, run.workflow_name), h("p", { class: "lead" }, pill(RESULT[run.status]), " ", live ? "Working on it now." : run.summary),
      h("p", { class: "muted" }, `${run.practice ? "Practice run" : "Run"} started ${later(run.started_at)} by ${run.started_by}`, !live && `. It took ${took(run.duration_ms)}`, ".")),
      h("div", { class: "row" }, live && button("Stop", act(() => api(`/runs/${id}/cancel`, { method: "POST" })), { symbol: "stop" }),
        !live && flowExists && button(run.practice ? "Practice again" : "Run again", act(async () => { const next = await api(`/workflows/${run.workflow_id}/run`, { method: "POST", body: { practice: run.practice } }); go(`run/${next.id}`); }), { symbol: "hand" }),
        !live && flowExists && run.practice && run.status === "success" && button("Run it for real", act(async () => { const next = await api(`/workflows/${run.workflow_id}/run`, { method: "POST", body: {} }); go(`run/${next.id}`); }), { kind: "strong" }))),
      !live && outputBar(run.workflow_name, words, { print: true }));
    fill(list, run.steps.map((step) => {
      const lines = stepWords(step);
      const long = lines.join("\n").length > 700;
      const text = h("div", { class: "result" }, lines.map((line) => h("p", { dir: "auto" }, line)));
      return h("li", { class: `step ${step.status}` }, h("span", { class: "bead" }, icon(step.status === "done" ? "check" : step.status === "failed" ? "cross" : blockOf(step.type).icon)),
        h("div", { class: "step-card" }, h("div", { class: "step-top" }, h("strong", {}, step.name), pill(STEP[step.status]),
          step.duration_ms > 0 && h("span", { class: "muted" }, took(step.duration_ms), step.attempts > 1 && `, ${step.attempts} tries`)),
        lines.length > 0 && (long ? h("details", {}, h("summary", {}, "Show what came out"), text) : text)));
    }));
    return live;
  };
  fill(main, top, list);
  const mine = visit;
  while ((await draw()) && mine === visit) await new Promise((done) => setTimeout(done, 500));
  if (mine === visit) refresh();
}

// Inbox, lists, files and activity ------------------------------------------------------------

async function inbox() {
  const box = h("ul", { class: "messages" });
  const draw = async () => {
    const list = await api("/inbox");
    if (!list.length) return fill(main, heading("Inbox"), empty("bell", "No messages yet", "When an automation has something to tell you, it appears here.", h("a", { class: "button strong", href: "#/new" }, "Set one up")));
    fill(main, heading("Inbox", undefined, list.some((item) => !item.is_read) && button("Mark all as read", act(async () => { await api("/inbox/read", { method: "POST" }); await refresh(); await draw(); }), { symbol: "check" })), box);
    fill(box, list.map((item) => h("li", { class: `card ${item.is_read ? "" : "unread"}` },
      h("div", { class: "card-top" }, h("h2", { dir: "auto" }, item.title), h("span", { class: "muted" }, when(item.timestamp))),
      item.body && h("p", { class: "message", dir: "auto" }, item.body),
      h("div", { class: "row between" }, outputBar(item.title, item.body), h("div", { class: "row" },
        item.run_id && h("a", { class: "button quiet", href: `#/run/${item.run_id}` }, "See the run"),
        !item.is_read && button("Mark as read", act(async () => { await api(`/inbox/${item.id}/read`, { method: "POST" }); await refresh(); await draw(); }), { kind: "quiet" }),
        button("", act(async () => { await api(`/inbox/${item.id}`, { method: "DELETE" }); await refresh(); await draw(); }), { kind: "plain round", symbol: "trash", title: "Delete this message" }))))));
  };
  await draw();
  let last = overview?.unread;
  keep(async () => { await refresh(); if (overview.unread !== last) { last = overview.unread; await draw(); } }, 5000);
}

function table(columns, rows, tool) {
  return h("div", { class: "table-box", tabIndex: 0, role: "region", "aria-label": "Table" }, h("table", {},
    h("thead", {}, h("tr", {}, columns.map((name) => h("th", { scope: "col", dir: "auto" }, name)), tool && h("th", {}, h("span", { class: "offscreen" }, "Remove")))),
    h("tbody", {}, rows.map((row) => h("tr", {}, columns.map((name) => h("td", { dir: "auto" }, shownValue(row.data[name]))), tool && h("td", {}, tool(row)))))));
}

async function lists() {
  const all = await api("/lists");
  fill(main, heading("Lists", "Tables that your automations fill in."), all.length
    ? h("ul", { class: "tiles" }, all.map((item) => h("li", {}, h("a", { class: "tile", href: `#/lists/${encodeURIComponent(item.name)}` }, h("span", { class: "bead" }, icon("list")), h("strong", { dir: "auto" }, item.name), h("span", { class: "muted" }, `${count(item.count, "row")}. Last added ${later(item.updated_at)}`)))))
    : empty("list", "No lists yet", "Use the step 'Add to a saved list' and its rows appear here.", button("Collect enquiries in a list", () => setUp(structuredClone(catalogue.recipes.find((item) => item.id === "collect-enquiries"))), { kind: "strong" })));
}

async function listPage(name) {
  const rows = await api(`/lists/rows?name=${encodeURIComponent(name)}`);
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row.data)))];
  const box = h("div", {});
  const shown = () => { const wanted = search.value.trim().toLowerCase(); return rows.filter((row) => !wanted || shownValue(row.data).toLowerCase().includes(wanted)); };
  const draw = () => {
    const list = shown();
    fill(box, h("p", { class: "muted" }, count(list.length, "row"), rows.length >= 500 && ". Showing the newest 500; the download has all of them"),
      table(columns, list, (row) => button("", act(async () => { await api(`/lists/rows/${row.id}`, { method: "DELETE" }); rows.splice(rows.indexOf(row), 1); draw(); }), { kind: "plain round", symbol: "trash", title: "Delete this row" })));
  };
  const search = h("input", { class: "input", type: "search", placeholder: "Search this list", "aria-label": "Search this list", oninput: draw });
  const words = () => shown().slice(0, 100).map((row, index) => `${index + 1}. ${columns.map((key) => `${key}: ${shownValue(row.data[key])}`).join(", ")}`).join("\n");
  fill(main, h("a", { class: "back", href: "#/lists" }, icon("back", 16), "Lists"), heading(name, undefined,
    h("a", { class: "button strong", href: `/api/v1/lists/download?name=${encodeURIComponent(name)}`, download: `${name}.csv` }, icon("download", 18), h("span", {}, "Download for Excel")),
    button("Delete the list", () => ask(`Delete the list '${name}'?`, `All ${count(rows.length, "row")} go for good. Download it first if you may need it.`, "Delete it", async () => { await api(`/lists?name=${encodeURIComponent(name)}`, { method: "DELETE" }); go("lists"); }), { symbol: "trash" })),
  h("div", { class: "row between" }, search, outputBar(name, words, { print: true })), box);
  draw();
}

async function files() {
  const draw = async () => {
    const { folder, files: all } = await api("/files");
    forgetChoices();
    const input = h("input", { type: "file", multiple: true, class: "offscreen", tabIndex: -1, "aria-hidden": "true", onchange: () => send([...input.files]) });
    const drop = h("div", { class: "drop" }, icon("upload", 26), h("p", {}, "Drop files here, or"), button("Choose files", () => input.click(), { kind: "strong" }), input,
      h("p", { class: "help" }, "Everything stays on this computer, in the folder ", h("code", {}, folder), ". You can also copy files there yourself."));
    const send = act(async (list) => {
      for (const file of list) await api(`/files/${encodeURIComponent(file.name)}`, { method: "PUT", body: file, raw: true });
      toast(`${count(list.length, "file")} added.`);
      await draw();
    });
    drop.addEventListener("dragover", (event) => { event.preventDefault(); drop.classList.add("over"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("over"));
    drop.addEventListener("drop", (event) => { event.preventDefault(); drop.classList.remove("over"); send([...event.dataTransfer.files]); });
    fill(main, heading("Files", "Spreadsheets for your automations to read, and the files they make."), drop,
      all.length > 0 && h("ul", { class: "rows" }, all.map((file) => h("li", {}, h("span", { class: "bead" }, icon(file.readable ? "table" : "file")),
        h("div", { class: "grow" }, h("strong", { dir: "auto" }, file.name), h("span", { class: "muted" }, `${file.size < 1024 ? `${file.size} bytes` : file.size < 1048576 ? `${Math.round(file.size / 1024)} KB` : `${(file.size / 1048576).toFixed(1)} MB`}, ${later(file.changed_at)}`)),
        file.readable && button("Look inside", act(async () => {
          const inside = await api(`/files/${encodeURIComponent(file.name)}/preview`);
          const words = () => inside.rows.map((row) => shownValue(row).replace(/\n/g, ", ")).join("\n");
          dialog(file.name, [h("p", { class: "muted" }, `${count(inside.count, "row")}, ${count(inside.columns.length, "column")}`, inside.count > 20 && ". These are the first 20"), outputBar(file.name, words), table(inside.columns, inside.rows.map((data) => ({ data })))], { wide: true });
        }), { kind: "quiet", symbol: "eye" }),
        h("a", { class: "button quiet", href: `/api/v1/files/${encodeURIComponent(file.name)}`, download: file.name }, icon("download", 18), h("span", {}, "Download")),
        button("", () => ask(`Delete '${file.name}'?`, "The file goes for good.", "Delete it", async () => { await api(`/files/${encodeURIComponent(file.name)}`, { method: "DELETE" }); await draw(); }), { kind: "plain round", symbol: "trash", title: `Delete ${file.name}` })))));
  };
  await draw();
}

async function activity() {
  let list = [];
  const box = h("ul", { class: "log" });
  const search = h("input", { class: "input", type: "search", placeholder: "Search", "aria-label": "Search the activity", oninput: () => draw() });
  const only = h("select", { class: "input", "aria-label": "What to show", onchange: () => draw() }, [["", "Everything"], ["ERROR", "Only problems"], ["WARNING", "Only warnings"]].map(([value, name]) => h("option", { value }, name)));
  const words = () => list.map((item) => `${when(item.timestamp)}: ${item.message}`).join("\n");
  const draw = async () => {
    const wanted = new URLSearchParams({ limit: 200, ...(only.value && { level: only.value }), ...(search.value.trim() && { search: search.value.trim() }) });
    list = (await api(`/logs/history?${wanted}`)).reverse();
    fill(box, list.length ? list.map((item) => h("li", { class: item.level.toLowerCase() }, h("time", { dateTime: item.timestamp }, when(item.timestamp)),
      item.level !== "INFO" && pill(item.level === "ERROR" ? ["Problem", "bad"] : ["Warning", "wait"]), h("span", { dir: "auto" }, item.message), item.run_id && link(`run/${item.run_id}`, "See the run")))
      : h("li", { class: "muted" }, "Nothing here."));
  };
  fill(main, heading("Activity", "Everything the app has done, as it happened."), h("div", { class: "row between" }, h("div", { class: "row" }, search, only), outputBar("Activity", words, { print: true })), box);
  await draw();
  keep(draw, 4000);
}

// Settings and help ----------------------------------------------------------------------------

const SERVICES = [["", "Choose yours, or fill it in below"], ["smtp.gmail.com|587|starttls", "Gmail"], ["smtp-mail.outlook.com|587|starttls", "Outlook.com"], ["smtp.office365.com|587|starttls", "Microsoft 365 (work)"], ["smtp.mail.yahoo.com|465|tls", "Yahoo"], ["smtp.mail.me.com|587|starttls", "iCloud"]];

async function settings() {
  const now = await api("/settings");
  const health = await fetch("/status").then((answer) => answer.json());
  const email = now.email;
  const text = (key, label, extra = {}) => {
    const id = `s-${key}`;
    return h("div", { class: "field" }, h("label", { class: "label", htmlFor: id }, label), h("input", { id, name: key, class: "input", value: email[key] ?? "", ...extra }));
  };
  const box = h("form", { class: "form", autocomplete: "off", onsubmit: act(async (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(box));
    await api("/settings", { method: "PUT", body: { email: { host: data.host.trim(), port: Number(data.port), security: data.security, user: data.user.trim(), password: data.password || null, name: data.name.trim(), address: data.address.trim() } } });
    toast("Your email settings are saved.");
    await settings();
  }) },
  h("div", { class: "field" }, h("label", { class: "label", htmlFor: "s-service" }, "Mail service"), h("select", { id: "s-service", class: "input", onchange: (event) => {
    const [host, port, security] = event.target.value.split("|");
    if (host) { box.elements.host.value = host; box.elements.port.value = port; box.elements.security.value = security; }
  } }, SERVICES.map(([value, name]) => h("option", { value, selected: Boolean(value) && value.startsWith(`${email.host}|`) }, name)))),
  text("address", "Your email address", { type: "email", placeholder: "you@example.com" }), text("name", "Name that people see"),
  text("user", "User name", { placeholder: "Usually your email address" }),
  text("password", "App password", { type: "password", value: "", autocomplete: "new-password", placeholder: email.password_saved ? "Saved. Leave empty to keep it" : "" }),
  h("p", { class: "help" }, "Most services want an 'app password', made in your mail account's security page, not your normal one. It is kept only in the data folder on this computer and is never shown again."),
  h("details", {}, h("summary", {}, "Server details"), text("host", "Server"), text("port", "Port", { type: "number", value: email.port ?? 587 }),
    h("div", { class: "field" }, h("label", { class: "label", htmlFor: "s-security" }, "Encryption"), h("select", { id: "s-security", name: "security", class: "input" }, [["starttls", "STARTTLS (usually port 587)"], ["tls", "TLS (usually port 465)"], ["none", "None (only on this computer)"]].map(([value, name]) => h("option", { value, selected: value === email.security }, name))))),
  h("div", { class: "row" }, button("Save", null, { kind: "strong", type: "submit" }), email.host && button("Send a test to myself", act(async () => {
    const done = await api("/settings/test-email", { method: "POST", body: { to: email.address || email.user } });
    toast(`Sent to ${done.sent_to}.`);
  }), { symbol: "mail" })));
  const popups = "Notification" in window;
  fill(main, heading("Settings"),
    h("section", { class: "card" }, h("h2", {}, "How the app is doing"), h("ul", { class: "checks" }, Object.values(health.components || {}).map((part) => h("li", {}, pill(part.status === "ready" ? ["Working", "done"] : ["Problem", "bad"]), part.message)))),
    h("section", { class: "card" }, h("h2", {}, "Email"), h("p", { class: "muted" }, "Only needed for automations that send email. Messages go out from your own account."), box),
    h("section", { class: "card form" }, h("h2", {}, "Messages and safety"),
      popups && h("label", { class: "tick" }, h("input", { type: "checkbox", checked: localStorage.getItem("popups") === "yes" && Notification.permission === "granted", onchange: async (event) => {
        const wanted = event.target.checked && (await Notification.requestPermission()) === "granted";
        event.target.checked = wanted;
        localStorage.setItem("popups", wanted ? "yes" : "no");
      } }), h("span", {}, "Show a pop-up on this computer when a message arrives and this page is open")),
      h("label", { class: "tick" }, h("input", { type: "checkbox", checked: now.allow_private_network, onchange: act(async (event) => { await api("/settings", { method: "PUT", body: { allow_private_network: event.target.checked } }); toast("Saved."); }) }),
        h("span", {}, "Allow addresses on my own network", h("span", { class: "help" }, "Leave this off unless an automation has to reach a device or program at home or in the office."))),
      h("p", { class: "muted" }, "Your data is in ", h("code", {}, now.data_folder), ". Copy that folder to make a backup.")));
}

function help() {
  const items = [
    ["Do I have to keep the app open?", "Yes. Automations run on this computer, so they run while the ZQAutoNXG window is open. If one was due while the app was closed, it can run as soon as you open the app again."],
    ["What is a practice run?", "It goes through every step and shows what would happen. It reads pages and files for real, but it sends nothing, saves nothing and makes no files."],
    ["What do the coloured tags in the text boxes mean?", "They stand for results from earlier steps, such as a total or a page title. Press 'Use a result' to add one, and use Backspace to remove it."],
    ["Can I use it from my phone or another computer?", "Yes, on the same network. Whoever set it up starts it with an access code, as the README explains, and everyone who opens it has to enter that code."],
    ["Can a form on my website send to it?", "Yes, with 'When something is sent to a link'. The website has to be able to reach the app, so the app must run on a server or an office computer that is open to it, with an access code set."],
    ["Does it use AI, or send my data anywhere?", "No. It has no AI service and no account. It opens only the addresses that you put in your automations, and your data stays in its folder on this computer."],
    ["Which voice reads aloud?", "The voice that is built into your device or browser. Nothing is sent to a voice company by this app."],
  ];
  const words = items.map(([question, answer]) => `${question}\n${answer}`).join("\n\n");
  fill(main, heading("Help", "Short answers to common questions."), outputBar("ZQAutoNXG help", words, { print: true }),
    h("div", { class: "faq" }, items.map(([question, answer]) => h("section", {}, h("h2", {}, question), h("p", {}, answer)))),
    h("p", { class: "muted" }, "For programmers: the ", h("a", { href: "/docs" }, "API description"), "."));
}

// Finding the right page -----------------------------------------------------------------------

async function show() {
  const [place, ...rest] = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  visit += 1;
  clearTimeout(timer);
  leave = null;
  document.querySelectorAll("dialog").forEach((box) => box.close());
  mark({ a: "", run: "", new: "" }[place] ?? place);
  const pages = { "": home, new: fresh, a: () => automation(rest[0]), run: () => runPage(rest[0]), inbox, lists: () => (rest[0] ? listPage(rest[0]) : lists()), files, activity, settings, help };
  const mine = visit;
  try {
    await (pages[place] || home)();
  } catch (error) {
    if (mine !== visit) return;
    if (error.status === 401 || error.status === 403) return begin();
    if (!(error instanceof Problem)) console.error(error);
    fill(main, empty("help", "This page could not be shown", error instanceof Problem ? error.message : "Something went wrong on this page.", button("Try again", show, { kind: "strong" }), h("a", { class: "button", href: "#/" }, "Go to Home")));
  }
  if (!["", "a", "run"].includes(place)) refresh().catch(() => {});
}

let lastHash = location.hash;
window.addEventListener("hashchange", () => {
  if (leave && location.hash !== lastHash) {
    const wanted = location.hash;
    if (!confirm(`${leave} Leave without saving?`)) { history.replaceState(null, "", lastHash || "#/"); return; }
    history.replaceState(null, "", wanted);
  }
  lastHash = location.hash;
  scrollTo(0, 0);
  show().then(() => main?.focus({ preventScroll: true }));
});
window.addEventListener("beforeunload", (event) => leave && event.preventDefault());

// Who may come in ------------------------------------------------------------------------------

function gate(title, ...content) {
  document.title = "ZQAutoNXG";
  fill(root, h("main", { class: "gate", id: "main" }, h("img", { src: "/ui/icon.svg", alt: "", width: 64, height: 64 }), h("h1", {}, title), content));
}

async function begin() {
  const { state } = await api("/session");
  if (state === "open") {
    catalogue ||= await api("/catalogue");
    frame();
    return show();
  }
  if (state === "code") {
    const code = h("input", { class: "input", type: "password", id: "code", autocomplete: "current-password", required: true });
    return gate("Enter the access code", h("form", { class: "form", onsubmit: act(async (event) => {
      event.preventDefault();
      await api("/session", { method: "POST", body: { code: code.value } });
      await begin();
    }) }, h("label", { class: "label", htmlFor: "code" }, "Access code"), code, button("Open", null, { kind: "strong", type: "submit" })));
  }
  if (state === "local") {
    return gate("This copy is private", h("p", {}, "It only answers the computer it runs on. To use it from here, its owner has to start it with an access code."));
  }
  const steps = ["On GitHub, press the green Code button, then Download ZIP.", "Open the ZIP file and copy its folder to your computer.", "In that folder, double-click 'Start ZQAutoNXG'. The first time takes a few minutes."];
  return gate("Let your computer do the repeating work", h("p", { class: "lead" }, "ZQAutoNXG watches websites, reads spreadsheets, warns you before dates expire and keeps lists, at the times you choose."),
    h("p", {}, "This web page is only an introduction. The app runs on your own computer, so your data stays with you."),
    h("ol", { class: "plain" }, steps.map((step) => h("li", {}, step))),
    h("a", { class: "button strong", href: "https://github.com/zubinqayam/ZQAutoNXG-V1", rel: "noopener" }, "Get it on GitHub"),
    outputBar("Get ZQAutoNXG", steps.map((step, index) => `${index + 1}. ${step}`).join("\n")));
}

begin().catch((error) => gate("The app is not answering", h("p", {}, error.message), button("Try again", () => location.reload(), { kind: "strong" })));

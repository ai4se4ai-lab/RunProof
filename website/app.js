"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const SVG = "http://www.w3.org/2000/svg";
const icon = (name) => {
  const svg = document.createElementNS(SVG, "svg");
  const use = document.createElementNS(SVG, "use");
  svg.setAttribute("class", "i");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `./assets/icons.svg#${name}`);
  svg.append(use);
  return svg;
};
const DATA = window.RUNPROOF;
const DOCS = "https://github.com/ai4se4ai-lab/RunProof/blob/main/";

/* Theme */
const darkQuery = matchMedia("(prefers-color-scheme: dark)");
const isDark = () => (document.documentElement.dataset.theme ?? (darkQuery.matches ? "dark" : "light")) === "dark";
const themeButton = $("#theme");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const nameTheme = () => { themeButton.setAttribute("aria-label", isDark() ? "Use light theme" : "Use dark theme"); };
themeButton.addEventListener("click", () => {
  const next = isDark() ? "light" : "dark";
  const apply = () => { document.documentElement.dataset.theme = next; nameTheme(); };
  try { localStorage.setItem("runproof-theme", next); } catch { /* the choice lasts for this page only */ }
  if (calm.matches || !document.startViewTransition) { apply(); return; }
  const box = themeButton.getBoundingClientRect();
  const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
  const reach = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.startViewTransition(apply).ready.then(() => document.documentElement.animate(
    { clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${reach}px at ${x}px ${y}px)`] },
    { duration: 480, easing: "cubic-bezier(.22, 1, .36, 1)", pseudoElement: "::view-transition-new(root)" },
  )).catch(() => { /* the theme changed; only the effect was skipped */ });
});
darkQuery.addEventListener("change", nameTheme);
nameTheme();

/* Navigation: mark the section in view, and close the small menu after a choice */
const seen = new IntersectionObserver((entries) => {
  for (const entry of entries) {
    const link = $(`.nav-links a[href="#${entry.target.id}"]`);
    if (entry.isIntersecting) link.setAttribute("aria-current", "true"); else link.removeAttribute("aria-current");
  }
}, { rootMargin: "-45% 0px -54% 0px" });
for (const link of $$(".nav-links a")) seen.observe($(link.getAttribute("href")));
$("#menu").addEventListener("click", (event) => { if (event.target.closest("a")) $("#menu").hidePopover?.(); });

/* Show a new verdict landing */
const land = (node) => { node.classList.remove("fresh"); void node.offsetWidth; node.classList.add("fresh"); };

/* Players: a story in steps. It plays once in view, never on its own with reduced motion. */
for (const player of $$("[data-player]")) {
  const last = Number(player.dataset.steps);
  let at = last;
  let timer = 0;
  let started = false;
  const button = (text, act) => {
    const node = el("button", { className: "button", type: "button", textContent: text });
    node.addEventListener("click", act);
    return node;
  };
  const show = (step) => {
    at = step;
    for (const part of $$("[data-at]", player)) {
      part.classList.toggle("later", Number(part.dataset.at) > at);
      part.classList.toggle("active", Number(part.dataset.at) === at);
    }
    for (const line of $$("[data-cap]", player)) line.classList.toggle("now", Number(line.dataset.cap) === at);
    count.textContent = `${at} of ${last}`;
    back.disabled = at === 1;
    next.disabled = at === last;
  };
  const stop = () => { clearInterval(timer); timer = 0; play.textContent = "Play"; };
  const run = () => {
    if (at === last) show(1);
    play.textContent = "Pause";
    timer = setInterval(() => { show(at + 1); if (at === last) stop(); }, 1900);
  };
  const move = (by) => { started = true; stop(); show(Math.min(last, Math.max(1, at + by))); };
  const play = button("Play", () => { started = true; if (timer) stop(); else run(); });
  const back = button("Back", () => move(-1));
  const next = button("Next", () => move(1));
  const count = el("span", { className: "count" });
  player.append(el("div", { className: "controls" }, play, back, next, count));
  player.classList.add("playing");
  show(last);
  new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting && !started && !calm.matches) { started = true; run(); }
    if (!entry.isIntersecting && timer) stop();
  }, { threshold: 0.35 }).observe(player);
}

/* Copy */
async function copy(text, button, label) {
  let message = "Copied";
  try { await navigator.clipboard.writeText(text); } catch { message = "Select and copy"; }
  button.textContent = message;
  $("#status").textContent = message;
  setTimeout(() => { button.textContent = label; }, 1600);
}
document.addEventListener("click", (event) => {
  const button = event.target.closest(".copy");
  if (button) copy($(`#${button.dataset.copy}`).textContent, button, "Copy");
});
const codeBlock = (id, text) => {
  const button = el("button", { className: "copy", type: "button", textContent: "Copy" });
  button.dataset.copy = id;
  return el("div", { className: "code" }, el("pre", { tabIndex: 0 }, el("code", { id, textContent: text })), button);
};
for (const prompt of $$(".prompt")) {
  const action = el("span", { textContent: "Copy" });
  prompt.append(el("span", { textContent: prompt.dataset.text }), action);
  prompt.addEventListener("click", () => copy(prompt.dataset.text, action, "Copy"));
}

/* Animations: the still is the last frame. They play in view, and never on their own with reduced motion. */
for (const figure of $$(".motion")) {
  const image = $("img", figure);
  const poster = image.getAttribute("src");
  let stopped = calm.matches;
  const button = el("button", { className: "button motion-toggle", type: "button" });
  const show = (playing) => {
    const source = playing ? image.dataset.gif : poster;
    if (image.getAttribute("src") !== source) image.src = source;
    button.textContent = playing ? "Pause" : "Play";
    button.setAttribute("aria-label", `${playing ? "Pause" : "Play"} animation`);
  };
  button.addEventListener("click", () => {
    stopped = image.getAttribute("src") !== poster;
    show(!stopped);
  });
  figure.append(button);
  show(false);
  new IntersectionObserver(([entry]) => { if (!stopped) show(entry.isIntersecting); }, { threshold: 0.3 }).observe(figure);
}

/* Gate lab: every decision was made by the CLI, see tools/capture.py */
const VERSIONS = { candidate: "Careful fix", shortcut: "Shortcut", incomplete: "Careful fix" };
const VERDICTS = { pass: "PASS", fail: "FAIL", insufficient_evidence: "NOT ENOUGH EVIDENCE" };
const SHORT = { pass: "Pass", fail: "Fail", insufficient_evidence: "Unknown" };
const cell = (state) => el("i", { className: { true: "", false: "no", gone: "gone" }[state], textContent: { true: "", false: "×", gone: "?" }[state] });
$("#trial-old").replaceChildren(...DATA.cases.baseline.map(cell));
$("#trial-new").replaceChildren(...DATA.cases.shortcut.map(cell));
for (const row of $$("[data-caught]")) {
  row.replaceChildren(...Array.from({ length: 33 }, (_, n) => el("i", { className: n < Number(row.dataset.caught) ? "" : "miss" })));
}
function lab() {
  const version = $("input[name=version]:checked").value;
  const limit = $("#limit").value;
  const cost = $("#cost").value;
  const outcome = DATA.outcomes[`${version}|${limit}|${cost}`];
  const verdict = $("#verdict");
  verdict.textContent = VERDICTS[outcome.decision];
  verdict.className = `verdict ${outcome.decision}`;
  land(verdict);
  const blocking = outcome.gates.find((gate) => gate.status === outcome.decision && outcome.decision !== "pass");
  const reason = blocking ? blocking.reason : "Every rule you set is met";
  $("#verdict-text").textContent = `${reason[0].toUpperCase()}${reason.slice(1)}. Exit code ${outcome.exit}.`;
  const results = version === "incomplete" ? [...DATA.cases.candidate.slice(0, 19), "gone"] : DATA.cases[version];
  const right = results.filter((value) => value === true).length;
  $("#base-cells").replaceChildren(...DATA.cases.baseline.map(cell));
  $("#new-cells").replaceChildren(...results.map(cell));
  $("#new-label").textContent = `${VERSIONS[version]}: ${right} of 20 correct${version === "incomplete" ? ", 1 missing" : ""}`;
  $("#gates").replaceChildren(...outcome.gates.map((gate) =>
    el("li", {}, el("b", { className: gate.status, textContent: SHORT[gate.status] }), el("span", { textContent: gate.reason }))));
  const file = version === "shortcut" ? "shortcut" : "candidate";
  $("#lab-command").textContent = `runproof compare baseline.jsonl ${file}.jsonl \\\n  --require-complete --max-new-failures ${limit}` +
    (cost === "none" ? "" : ` \\\n  --min-cost-reduction ${cost}`);
}
$("#lab").addEventListener("change", lab);
$(".lab-controls").addEventListener("submit", (event) => event.preventDefault());
lab();

/* Five changes: the numbers were recorded, see tools/scenarios.py. The diffs and lessons explain them. */
const USES = {
  read: ["swap", "Remove a repeated read", "The agent asks for one order twice",
    ["-order = get_order(order_id)", "-policy = check(get_order(order_id))", "+order = get_order(order_id)", "+policy = check(order)"],
    "Half the lookups, the same answers. Ship it."],
  model: ["cpu", "Switch to a cheaper model", "One line, a large saving",
    ["-MODEL = \"large-model\"", "+MODEL = \"small-model\""],
    "The saving is real, and so are the wrong answers. Fix those cases, or keep the larger model for them."],
  prompt: ["scissors", "Shorten the prompt", "Fewer instructions, fewer tokens",
    [" You answer questions about orders.", "-Refunds after 30 days need a manager.", "-Always name the carrier.", " Be brief."],
    "11 of 12 looks like a good score. It still broke a case that worked, and you know which one."],
  history: ["clock-counter-clockwise", "Trim the history", "Long chats resend everything",
    ["-messages = history", "+messages = history[-6:]"],
    "Two long chats caused the growth. Trimming them changed no answer in these cases."],
  partial: ["hourglass-medium", "Trust a rerun that stopped", "The script ended after nine cases",
    [" # the repeated-read fix, rerun", " # case-010, case-011 and case-012 never ran"],
    "Nine of nine looks perfect. RunProof does not call it a pass, because three cases are missing."],
};
const money = (value) => `USD ${Number(value).toFixed(4)}`;
const number = (value) => value.toLocaleString("en-US");
function selectUse(key) {
  const [, , , diff, lesson] = USES[key];
  const real = DATA.scenarios[key];
  for (const button of $("#use-list").children) button.setAttribute("aria-pressed", button.dataset.use === key);
  const kinds = { "-": "del", "+": "add", " ": "" };
  const states = Array.from({ length: 12 }, (_, index) => {
    const id = `case-${String(index + 1).padStart(3, "0")}`;
    return real.missing.includes(id) ? "gone" : !real.failing.includes(id);
  });
  const ran = 12 - real.missing.length;
  const named = real.failing.length ? `Now wrong: ${real.failing.join(", ")}.` : real.missing.length ? `Missing: ${real.missing.join(", ")}.` : "No case got worse.";
  const stamp = el("p", { className: `stamp ${real.decision}`, textContent: VERDICTS[real.decision] });
  const metric = (label, name, format) => {
    const [before, after, saved] = real.metrics[name];
    const change = Number(saved) ? `-${(Number(saved) * 100).toFixed(0)}%` : "same";
    return el("div", {}, el("dt", { textContent: label }), el("dd", { textContent: change }), el("dd", { textContent: `${format(before)} to ${format(after)}` }));
  };
  const parts = [
    el("h3", { textContent: "The change" }),
    el("pre", { className: "diff", tabIndex: 0 }, ...diff.map((line) => el("span", { className: kinds[line[0]], textContent: line }))),
    el("div", { className: "use-result" },
      el("div", {}, stamp, el("div", { className: "cells" }, ...states.map(cell)),
        el("p", { className: "count", textContent: `${ran - real.failing.length} of ${ran} correct. ${named}` })),
      el("dl", { className: "nums" }, metric("Estimated cost", "cost", money), metric("Input tokens", "input_tokens", number), metric("Tool calls", "tool_calls", number))),
    el("p", { className: "lesson", textContent: lesson }),
  ];
  if (real.finding && key !== "partial") {
    parts.push(el("p", { className: "hint" }, icon("magnifying-glass"), el("span", { textContent: `Before the change, runproof report said: ${real.finding[1]}` })));
  }
  $("#use-detail").replaceChildren(...parts);
  land(stamp);
}
for (const [key, [glyph, title, text]] of Object.entries(USES)) {
  const button = el("button", { type: "button" }, el("span", { className: "tile" }, icon(glyph)),
    el("span", {}, el("b", { textContent: title }), el("span", { textContent: text })));
  button.dataset.use = key;
  button.addEventListener("click", () => selectUse(key));
  $("#use-list").append(button);
}
selectUse("model");

/* Assistants. Facts come from docs/hosts and docs/hosts/compatibility.md. */
const REAL = "Tested in real sessions with a local model";
const FILES_ONLY = "Experimental: files follow the vendor's docs, app not run";
const HOSTS = [
  { id: "claude-code", mark: "claudecode", name: "Claude Code", status: REAL, files: ".mcp.json and .claude/skills/runproof/",
    confirm: "Restart, approve the project server, then run /mcp. It should list runproof as connected.",
    choose: "Claude sees the skill description and can choose RunProof by itself.",
    other: "Or use the native plugin, not both: claude plugin marketplace add /path/to/RunProof, then claude plugin install runproof@srvmind." },
  { id: "codex", mark: "open-ai-logo", name: "OpenAI Codex", status: `${REAL} (CLI)`, files: ".codex/config.toml and .agents/skills/runproof/",
    confirm: "Trust the project, restart, then run codex mcp list. It should show runproof as enabled.",
    choose: "Recent versions show the model only skill names by default, so name RunProof in your first request.",
    other: "The native plugin offers the skill and demo, but cannot see your project's traces. Use this setup for those." },
  { id: "gemini-cli", mark: "googlegemini", name: "Gemini CLI", status: "Connects. No session with a model yet", files: ".gemini/settings.json and .gemini/skills/runproof/",
    confirm: "Trust the folder, restart, then run gemini mcp list and gemini skills list.",
    choose: "Gemini asks you before it activates the skill.",
    other: "Or install the extension: gemini extensions install /path/to/RunProof/integrations/bundles/gemini-cli" },
  { id: "opencode", mark: "opencode", name: "OpenCode", status: REAL, files: "opencode.json and .opencode/skills/runproof/",
    confirm: "Restart, then run opencode mcp list. It should show runproof as connected.",
    choose: "OpenCode shows skill descriptions to the model. Your permission settings decide what needs approval.",
    other: "Works with the model you already configured, including local ones." },
  { id: "cursor", mark: "cursor", name: "Cursor", status: FILES_ONLY, files: ".cursor/mcp.json and .cursor/skills/runproof/",
    confirm: "Restart, open Customize and check that runproof is enabled with six tools.",
    choose: "The agent asks before it runs a tool, unless you changed that.",
    other: "If you try it, please report the result with the integration issue form." },
  { id: "copilot-vscode", mark: "githubcopilot", name: "GitHub Copilot", status: FILES_ONLY, files: ".mcp.json and .github/skills/runproof/",
    confirm: "Restart VS Code, open Chat: Open Customizations and look for runproof under MCP Servers.",
    choose: "Copilot can load the skill in a trusted workspace. VS Code asks before it runs a tool.",
    other: "GitHub-hosted coding agents run on another machine and cannot reach this server." },
  { id: "windsurf", mark: "windsurf", name: "Windsurf", status: FILES_ONLY, files: ".devin/mcp_config.json and .devin/skills/runproof/",
    confirm: "Restart, open Customize, refresh the MCP list and look for runproof.",
    choose: "The agent asks before it calls an MCP tool.",
    other: "Older versions use other paths. The guide has a template to copy." },
  { id: "cline", mark: "cline", name: "Cline", status: "Connects. No session with a model yet", files: "~/.cline/data/settings/cline_mcp_settings.json and ~/.cline/skills/runproof/", flags: " --scope user",
    confirm: "Accept the trust question, then run cline config mcp. It should list runproof.",
    choose: "Cline asks before a tool call, unless you turned on automatic approval.",
    other: "Cline has no project scope, so the server stays bound to the project where you ran setup." },
  { id: "other", mark: "modelcontextprotocol", name: "Other MCP client", status: "Not tested", guide: "docs/hosts/README.md" },
  { id: "hosted", mark: "chat-circle-text", name: "ChatGPT and web chats", status: "Cannot reach a local server", guide: "docs/hosts/README.md" },
];
const fact = (title, text) => el("div", {}, el("h4", { textContent: title }), el("p", { textContent: text }));
function hostBody(host) {
  if (host.id === "other") {
    const args = ["-I", "-m", "runproof", "mcp", "serve", "--stdio", "--project-root", "/absolute/path/to/project"];
    const config = { mcpServers: { runproof: { command: "/absolute/path/to/python", args } } };
    return [el("p", { className: "intro", textContent: "Any client that starts local stdio servers, such as Claude Desktop or JetBrains AI Assistant, can use this entry. Point it to the Python that has RunProof with the mcp extra." }),
      codeBlock("host-setup", JSON.stringify(config, null, 2))];
  }
  if (host.id === "hosted") {
    return [el("p", { className: "intro", textContent: "Web chats and cloud agents run on another machine. Do not open a tunnel to yours. Create a report, read it, and upload it yourself if your policy allows that." }),
      codeBlock("host-setup", "runproof compare baseline.jsonl candidate.jsonl \\\n  --format json --out result.json")];
  }
  const flag = `--host ${host.id}${host.flags ?? ""}`;
  return [
    codeBlock("host-setup", [`python -m pip install "/path/to/RunProof[mcp]"   # Python 3.11+`, `runproof agent setup ${flag}            # preview`,
      `runproof agent setup ${flag} --apply`, `runproof agent check ${flag}`].join("\n")),
    el("div", { className: "host-grid" }, fact("What it writes", `${host.files}, plus a receipt for clean removal`),
      fact("Confirm it", host.confirm), fact("When it is used", host.choose), fact("Good to know", host.other)),
    el("h4", { className: "first", textContent: "First request" }),
    codeBlock("host-prompt", "Use RunProof to compare my agent versions."),
  ];
}
const tabs = $("#host-tabs");
const panel = $("#host-panel");
function selectHost(host, focus = false) {
  for (const tab of tabs.children) {
    const active = tab.id === `tab-${host.id}`;
    tab.setAttribute("aria-selected", active);
    tab.tabIndex = active ? 0 : -1;
    if (active && focus) tab.focus();
  }
  panel.setAttribute("aria-labelledby", `tab-${host.id}`);
  panel.replaceChildren(
    el("div", { className: "host-head" }, el("h3", { textContent: host.name }), el("p", { textContent: host.status })),
    ...hostBody(host),
    el("p", { className: "host-link" }, el("a", { href: `${DOCS}${host.guide ?? `docs/hosts/${host.id}.md`}`, textContent: "Read the full guide" })));
}
for (const host of HOSTS) {
  const tab = el("button", { type: "button", id: `tab-${host.id}` }, icon(host.mark), host.name);
  tab.setAttribute("role", "tab");
  tab.setAttribute("aria-controls", "host-panel");
  tab.addEventListener("click", () => selectHost(host));
  tabs.append(tab);
}
tabs.addEventListener("keydown", (event) => {
  const at = [...tabs.children].indexOf(document.activeElement);
  const last = HOSTS.length - 1;
  const step = { ArrowDown: at + 1, ArrowRight: at + 1, ArrowUp: at - 1, ArrowLeft: at - 1, Home: 0, End: last }[event.key];
  if (step === undefined) return;
  event.preventDefault();
  selectHost(HOSTS[(step + HOSTS.length) % HOSTS.length], true);
});
selectHost(HOSTS[0]);

/* MCP tools: replies recorded from the real server */
const TOOLS = {
  runproof_demo: ["Show the synthetic example", "Show me RunProof.", "runproof agent demo --format json"],
  runproof_discover: ["Find datasets and pairs", "What have we recorded so far?", "ls .runproof/*.jsonl"],
  runproof_analyze: ["Diagnose one version", "Are we repeating any tool calls?", "runproof report --input baseline.jsonl --format json"],
  runproof_compare: ["Decide between two versions", "Did my change break anything?", "runproof compare baseline.jsonl shortcut.jsonl \\\n  --require-complete --max-new-failures 0 --format json"],
  runproof_evidence: ["Show the calls behind a result", "Why does that case fail now?", "runproof inspect --input shortcut.jsonl --run-id RUN_ID"],
  runproof_recipe: ["Get an example to adapt", "Add this check to our pull requests.", "runproof policy init --dry-run"],
};
const NOTES = {
  runproof_evidence: "Before, the case made two lookups and one model call. After, it made no lookup at all: the price came from another customer's cached parcel.",
};
const list = $("#tool-list");
function selectTool(name) {
  const [, ask, command] = TOOLS[name];
  const call = DATA.mcp.find((entry) => entry.tool === name);
  for (const button of list.children) button.setAttribute("aria-pressed", button.dataset.tool === name);
  const reply = el("div", { className: "reply" }, el("p", { textContent: call.result.summary }));
  if (NOTES[name]) reply.append(el("p", { textContent: NOTES[name] }));
  if (call.result.next_action) reply.append(el("p", { textContent: `Next: ${call.result.next_action}` }));
  $("#tool-detail").replaceChildren(
    el("h3", { textContent: "You ask" }), el("blockquote", { textContent: ask }),
    el("h3", { textContent: `The tool replies: ${call.result.decision.replaceAll("_", " ")}` }), reply,
    el("details", {}, el("summary", { textContent: "Full call and reply" }),
      el("pre", { tabIndex: 0, textContent: JSON.stringify({ arguments: call.arguments, result: call.result }, null, 2) })),
    el("h3", { textContent: "Without an assistant" }), codeBlock("tool-command", command));
}
for (const [name, [purpose]] of Object.entries(TOOLS)) {
  const button = el("button", { type: "button" }, el("code", { textContent: name }), el("span", { textContent: purpose }));
  button.dataset.tool = name;
  button.addEventListener("click", () => selectTool(name));
  list.append(button);
}
selectTool("runproof_compare");

/* Calculator */
function calculate() {
  const [runs, before, after, cases, bad] = ["runs", "old", "new", "cases", "bad"].map((id) => $(`#k-${id}`).valueAsNumber);
  const valid = [runs, before, after, cases, bad].every((n) => Number.isFinite(n) && n >= 0) && cases >= 1 && bad <= cases;
  const saving = runs * (before - after);
  $("#o-label").textContent = valid && saving < 0 ? "You would pay an extra" : "You would save";
  $("#o-save").textContent = valid ? `USD ${Math.abs(saving).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : "-";
  $("#o-bad").textContent = valid ? Math.round((runs * bad) / cases).toLocaleString("en-US") : "-";
  $("#o-bad").classList.toggle("bad", valid && bad > 0);
  $("#o-note").textContent = valid
    ? "This assumes that your cases represent real traffic. RunProof does not make that projection. It gives you the measured inputs."
    : "Fill in every field with zero or more. Newly failing cases cannot exceed the cases compared.";
}
$("#calc").addEventListener("input", calculate);
$("#calc").addEventListener("submit", (event) => event.preventDefault());
calculate();

"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const DATA = window.RUNPROOF;
const DOCS = "https://github.com/ai4se4ai-lab/RunProof/blob/main/";

/* Theme */
const darkQuery = matchMedia("(prefers-color-scheme: dark)");
const isDark = () => (document.documentElement.dataset.theme ?? (darkQuery.matches ? "dark" : "light")) === "dark";
const themeButton = $("#theme");
const nameTheme = () => { themeButton.textContent = isDark() ? "Light theme" : "Dark theme"; };
themeButton.addEventListener("click", () => {
  const next = isDark() ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem("runproof-theme", next); } catch { /* the choice lasts for this page only */ }
  nameTheme();
});
darkQuery.addEventListener("change", nameTheme);
nameTheme();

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
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
for (const figure of $$(".motion")) {
  const image = $("img", figure);
  const poster = image.getAttribute("src");
  let stopped = still;
  const button = el("button", { className: "button quiet motion-toggle", type: "button" });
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
function lab() {
  const version = $("input[name=version]:checked").value;
  const limit = $("#limit").value;
  const cost = $("#cost").value;
  const outcome = DATA.outcomes[`${version}|${limit}|${cost}`];
  const verdict = $("#verdict");
  verdict.textContent = VERDICTS[outcome.decision];
  verdict.className = `verdict ${outcome.decision}`;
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

/* Assistants. Facts come from docs/hosts and docs/hosts/compatibility.md. */
const REAL = "Tested in real sessions with a local model";
const FILES_ONLY = "Experimental: files follow the vendor's docs, app not run";
const HOSTS = [
  { id: "claude-code", name: "Claude Code", status: REAL, files: ".mcp.json and .claude/skills/runproof/",
    confirm: "Restart, approve the project server, then run /mcp. It should list runproof as connected.",
    choose: "Claude sees the skill description and can choose RunProof by itself.",
    other: "Or use the native plugin, not both: claude plugin marketplace add /path/to/RunProof, then claude plugin install runproof@srvmind." },
  { id: "codex", name: "OpenAI Codex", status: `${REAL} (CLI)`, files: ".codex/config.toml and .agents/skills/runproof/",
    confirm: "Trust the project, restart, then run codex mcp list. It should show runproof as enabled.",
    choose: "Recent versions show the model only skill names by default, so name RunProof in your first request.",
    other: "The native plugin offers the skill and demo, but cannot see your project's traces. Use this setup for those." },
  { id: "gemini-cli", name: "Gemini CLI", status: "Connects. No session with a model yet", files: ".gemini/settings.json and .gemini/skills/runproof/",
    confirm: "Trust the folder, restart, then run gemini mcp list and gemini skills list.",
    choose: "Gemini asks you before it activates the skill.",
    other: "Or install the extension: gemini extensions install /path/to/RunProof/integrations/bundles/gemini-cli" },
  { id: "opencode", name: "OpenCode", status: REAL, files: "opencode.json and .opencode/skills/runproof/",
    confirm: "Restart, then run opencode mcp list. It should show runproof as connected.",
    choose: "OpenCode shows skill descriptions to the model. Your permission settings decide what needs approval.",
    other: "Works with the model you already configured, including local ones." },
  { id: "cursor", name: "Cursor", status: FILES_ONLY, files: ".cursor/mcp.json and .cursor/skills/runproof/",
    confirm: "Restart, open Customize and check that runproof is enabled with six tools.",
    choose: "The agent asks before it runs a tool, unless you changed that.",
    other: "If you try it, please report the result with the integration issue form." },
  { id: "copilot-vscode", name: "GitHub Copilot", status: FILES_ONLY, files: ".mcp.json and .github/skills/runproof/",
    confirm: "Restart VS Code, open Chat: Open Customizations and look for runproof under MCP Servers.",
    choose: "Copilot can load the skill in a trusted workspace. VS Code asks before it runs a tool.",
    other: "GitHub-hosted coding agents run on another machine and cannot reach this server." },
  { id: "windsurf", name: "Windsurf", status: FILES_ONLY, files: ".devin/mcp_config.json and .devin/skills/runproof/",
    confirm: "Restart, open Customize, refresh the MCP list and look for runproof.",
    choose: "The agent asks before it calls an MCP tool.",
    other: "Older versions use other paths. The guide has a template to copy." },
  { id: "cline", name: "Cline", status: "Connects. No session with a model yet", files: "~/.cline/data/settings/cline_mcp_settings.json and ~/.cline/skills/runproof/", flags: " --scope user",
    confirm: "Accept the trust question, then run cline config mcp. It should list runproof.",
    choose: "Cline asks before a tool call, unless you turned on automatic approval.",
    other: "Cline has no project scope, so the server stays bound to the project where you ran setup." },
  { id: "other", name: "Other MCP client", status: "Not tested", guide: "docs/hosts/README.md" },
  { id: "hosted", name: "ChatGPT and web chats", status: "Cannot reach a local server", guide: "docs/hosts/README.md" },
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
  const tab = el("button", { type: "button", id: `tab-${host.id}`, textContent: host.name });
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

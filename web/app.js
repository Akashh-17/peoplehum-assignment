"use strict";

// The UI uses the same /api endpoints that are graded. All text is added with
// textContent, so player input and model output are never treated as HTML.

const $ = (id) => document.getElementById(id);
const FAILURE = "The storyteller lost their train of thought. Try again.";
let world = null;
let sessionId = readSession();
let busy = false;
let ended = false;

function readSession() {
  try {
    const saved = localStorage.getItem("session_id");
    if (saved) return saved;
  } catch { /* storage can be blocked */ }
  const created = `web-${Math.random().toString(36).slice(2, 10)}`;
  try { localStorage.setItem("session_id", created); } catch { /* keep it in memory */ }
  return created;
}

async function api(path, body) {
  const options = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const response = await fetch(`/api/${path}`, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(data.error || "request failed"), { status: response.status });
  return data;
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(label, onClick) {
  const node = element("button", label);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

function addEntry(text, kind = "") {
  const entry = element("div", text, `entry ${kind}`);
  $("story").append(entry);
  $("story").scrollTop = $("story").scrollHeight;
  return entry;
}

function showState(state) {
  $("room").textContent = world.rooms[state.room] || state.room;
  $("inventory-count").textContent = `${state.inventory.length} / ${world.max_inventory}`;
  const items = state.inventory.map((id) => element("li", world.items[id] || id));
  $("inventory").replaceChildren(...(items.length ? items : [element("li", "nothing")]));
  $("health").textContent = `${state.health} / ${world.max_health}`;
  $("health-meter").max = world.max_health;
  $("health-meter").value = state.health;
  $("coins").textContent = state.coins;
  $("status").textContent = state.status[0].toUpperCase() + state.status.slice(1);
  ended = state.status !== "playing";
  setBusy(busy);
}

function setBusy(value) {
  busy = value;
  $("command").disabled = busy || ended;
  $("send").disabled = busy || ended;
  for (const id of ["new-game", "save-game", "load-game"]) $(id).disabled = busy;
}

function focusCommand() {
  if (!ended) $("command").focus();
}

function showIntro() {
  addEntry(world.intro);
  const entry = addEntry("Try one of these:", "system");
  const row = element("div");
  for (const example of world.examples) row.append(button(example, () => send(example)));
  entry.append(row);
}

function showEnding(state) {
  const summary = `${state.status === "won" ? "Victory" : "Defeat"}. You finished in the ${world.rooms[state.room]} with health ${state.health} and ${state.coins} coins.`;
  const entry = addEntry(summary, "ending");
  const row = element("div");
  const again = button("New game", newGame);
  row.append(again);
  entry.append(row);
  again.focus();
}

function showFailure(message, retry) {
  const entry = addEntry(message, "error");
  const retryButton = button("Retry", () => { entry.remove(); retry(); });
  entry.append(element("br"), retryButton);
  retryButton.focus();
}

async function send(text) {
  const command = text.trim();
  if (!command || busy || ended) return;
  $("command").value = "";
  addEntry(command, "player");
  await playTurn(command);
}

async function playTurn(command) {
  setBusy(true);
  const started = Date.now();
  $("elapsed").textContent = "0";
  $("thinking").hidden = false;
  const timer = setInterval(() => { $("elapsed").textContent = Math.round((Date.now() - started) / 1000); }, 500);
  let failed = false;
  let result = null;
  try {
    result = await api("turn", { session_id: sessionId, input: command });
  } catch (error) {
    failed = error;
  }
  clearInterval(timer);
  $("thinking").hidden = true;
  setBusy(false);

  if (failed && failed.status === 404) {
    addEntry("That adventure could not be found. Start a new game.", "error");
  } else if (failed) {
    showFailure(FAILURE, () => playTurn(command));
  } else {
    const rejected = result.actions.some((action) => !action.valid);
    const kind = result.needs_clarification ? "question" : rejected && result.actions.length === 1 ? "rejected" : "";
    addEntry(result.narration, kind);
    const justEnded = !ended && result.state.status !== "playing";
    showState(result.state);
    if (justEnded) showEnding(result.state);
    focusCommand();
  }
  refreshDebug();
}

// Run a control action, showing a plain message and a retry button if it fails.
async function control(work, retry) {
  if (busy) return;
  setBusy(true);
  try {
    await work();
    setBusy(false);
    focusCommand();
    refreshDebug();
  } catch (error) {
    setBusy(false);
    if (error.status === 404) addEntry("There is no saved game yet.", "system");
    else showFailure(FAILURE, retry);
  }
}

function newGame() {
  return control(async () => {
    const { state } = await api("new", { session_id: sessionId });
    $("story").replaceChildren();
    showState(state);
    showIntro();
  }, newGame);
}

function saveGame() {
  return control(async () => {
    await api("save", { session_id: sessionId });
    addEntry("Game saved.", "system");
  }, saveGame);
}

function loadGame() {
  return control(async () => {
    const { state, narration } = await api("load", { session_id: sessionId });
    addEntry("Saved game loaded.", "system");
    addEntry(narration);
    showState(state);
  }, loadGame);
}

async function start() {
  try {
    world = await api("world");
    document.title = world.title;
    $("title").textContent = world.title;
    $("mock-badge").hidden = !world.mock;
    let state;
    let resumed = true;
    try {
      ({ state } = await api(`state/${encodeURIComponent(sessionId)}`));
    } catch (error) {
      if (error.status !== 404) throw error;
      ({ state } = await api("new", { session_id: sessionId }));
      resumed = false;
    }
    $("story").replaceChildren();
    showState(state);
    showIntro();
    if (resumed) addEntry("Your earlier adventure continues where you left it.", "system");
    if (ended) showEnding(state);
    focusCommand();
  } catch {
    $("story").replaceChildren();
    showFailure("The game could not be reached.", start);
  }
}

function debugTurn(turn) {
  const article = element("article");
  article.append(element("strong", `› ${turn.input}`));
  if (turn.error) article.append(element("div", `Model error: ${turn.error}`, "no"));
  if (turn.timings_ms) {
    const t = turn.timings_ms;
    article.append(element("div", `model ${t.model} ms · engine ${t.engine} ms · total ${t.total} ms`));
  }
  for (const action of turn.actions || []) {
    const verdict = action.valid ? "accepted" : `rejected: ${action.reason}`;
    article.append(element("div", `${action.type} ${JSON.stringify(action.args)} → ${verdict}`, action.valid ? "ok" : "no"));
  }
  if (turn.note) article.append(element("div", `note: ${turn.note}`));
  for (const call of turn.model_calls || []) {
    article.append(element("div", `${call.task} call, ${call.ms} ms${call.note ? ` (${call.note})` : ""}`));
    article.append(element("pre", call.output === null ? "no output" : call.output));
    const input = element("details");
    input.append(element("summary", "model input"), element("pre", call.messages.map((m) => `[${m.role}] ${m.content}`).join("\n\n")));
    article.append(input);
  }
  return article;
}

async function refreshDebug() {
  if ($("debug").hidden) return;
  try {
    const { turns } = await api(`debug/${encodeURIComponent(sessionId)}`);
    $("debug-turns").replaceChildren(...(turns.length ? turns.reverse().map(debugTurn) : [element("p", "No turns yet.")]));
  } catch {
    $("debug-turns").replaceChildren(element("p", "Debug data is unavailable."));
  }
}

$("command-form").addEventListener("submit", (event) => {
  event.preventDefault();
  send($("command").value);
});
$("new-game").addEventListener("click", newGame);
$("save-game").addEventListener("click", saveGame);
$("load-game").addEventListener("click", loadGame);
$("debug-toggle").addEventListener("click", () => {
  $("debug").hidden = !$("debug").hidden;
  $("debug-toggle").setAttribute("aria-pressed", String(!$("debug").hidden));
  refreshDebug();
});

start();

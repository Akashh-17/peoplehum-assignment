# AI Game Master: Design

Date: 2026-11-30. Status: approved before the build.

> This is the design as approved before coding. Testing on the real model changed parts of it, mainly narration and movement. [DECISIONS.md](../DECISIONS.md) describes the current behaviour.

## 1. Intent

Build a text adventure engine in which a small local model handles language and code decides what happens. It is a take-home assessment for an AI developer role. The submission must pass an automated API run and a human review.

**Goals**
- No rule is ever broken, whatever the player types or the model outputs.
- Commands become the correct actions. Unclear commands get a question.
- Narration matches what happened.
- A developer can see why each action was accepted or rejected.

**Non-goals:** graphics, accounts, multiplayer, combat, cloud deployment, streaming (FR-16), hints (FR-17).

**Anti-goals:** features that half work, claims without measurements, anything that only runs on one laptop.

## 2. Constraints

- The candidate brief is the only source. No starter kit was provided.
- Local model through an OpenAI-compatible API. `qwen3:4b` is the grading model.
- `/api/health`, `/api/new` and `/api/turn` match section 8 of the brief exactly.
- Target build time is about 3 hours.
- No secrets or machine-specific paths in code.

## 3. Approaches

| Option | Trade-off | Result |
|---|---|---|
| A. One prompt that parses, judges and narrates | Least code, but rules depend on the model | Rejected |
| B. Parser returns item IDs, code validates, model narrates | Simple, but the model can silently pick the wrong item | Not chosen |
| C. Parser returns intent and the player's words, code resolves IDs, code validates, model narrates, code checks the narration | More code and tests, but ambiguity and invented items are handled in code | **Chosen by the candidate** |

## 4. Missing starter kit

The brief says each candidate gets a kit whose files override the brief. We have none, so we write the files ourselves and state this in `README.md` and `DECISIONS.md`.

- `world.yaml`: follows the schema in the brief's excerpt, and reuses its IDs (`cellar`, `kitchen`, `hall`, `shop`, `tower_stairs`, `lantern_room`, `oil_lamp`, `iron_key`, `marlo`, `beacon_lit`) so the brief's API examples work. It has 8 rooms, 12 items, 2 locked doors with keys and 1 shopkeeper.
- `RULES.md`: the "rules in short" table, plus the health effects, consumed items and use effects of our world.
- `eval/sample_sessions.jsonl` (5 sessions, about 60 turns) and `eval/walkthrough.txt`.

**Effects live in data.** Health changes, consumed items, flags and use effects are declared in `world.yaml`, using keys we add to the excerpt's schema. No room, item or price is named in Python.

**Limits of this:** a kit with the same schema can be swapped in through `WORLD_PATH`. A different schema would need loader changes. We cannot know what the hidden sessions expect. Because we write the expected results too, our accuracy figures are self-authored. Expected results are written before the first real model run.

**Recommended action:** email the address in the invitation to ask about the kit. The build does not wait for the answer.

## 5. Stack

Python 3.12 (Docker image), FastAPI, Pydantic v2, `httpx`, PyYAML `safe_load`, `sqlite3`, plain HTML/CSS/JS served at `/`, pytest, Ruff, Makefile, Docker Compose. No agent framework.

## 6. Components

| Module | Does | Depends on |
|---|---|---|
| `world` | Loads and checks `world.yaml` at startup | YAML |
| `engine` | `apply(state, action, world)` returns a new state and an event. Pure, no I/O | `world` |
| `invariants` | Checks conservation, bounds and legal transitions. Written separately from engine logic | `world` |
| `resolver` | Turns the player's words into IDs, or reports ambiguity or no match | `world`, state |
| `llm` | One client interface: real (`httpx`) and mock (rule based) | config |
| `parser` | Prompt, schema check, one retry | `llm` |
| `narrator` | Prompt from events and visible facts, shopkeeper variant, guard, templates | `llm` |
| `turn` | Runs one turn and decides what to save | all above |
| `store` | SQLite state and save slot; JSONL turn log | `sqlite3` |
| `api` | Routes, error shapes, per-session lock | `turn`, `store` |
| `web/` | Play screen, state panel, debug panel, controls | the API |

## 7. Turn flow and decisions

1. Unknown session returns 404. A finished game returns 200 with no actions and no model call.
2. If a clarification is pending and the reply only names one candidate, code resumes the stored actions without a parser call. Otherwise the pending question is dropped and the reply is parsed as a new command.
3. The parser returns a list of actions with the player's words for each thing. It gets the action schema, a compact view of the room, inventory and exits, and the last 2 turns.
4. Each action is resolved and applied in order to a working copy. Resolution happens after the previous action, because moving changes what is visible.
5. At the first invalid action, stop. Earlier actions stay applied. The invalid one is listed with `valid: false`; later ones are not listed. Also stop when the game is won or lost.
6. **Ambiguity at any step discards the whole working copy.** The response has `needs_clarification: true`, no actions and unchanged public state, as the contract requires. The full action list is stored for the reply.
7. The narrator writes from events only. It does not get the raw command.
8. Save state once, at the end, in one transaction.

**Resolver**
- Matches against IDs and names from `world.yaml`. Two or more matches in scope is ambiguous.
- Words naming no known thing produce a rejected action with reason `unknown_item`, keeping the raw words as the argument.
- Words must appear in the player's text or the pending question. "It" resolves from the last referenced thing if exactly one fits; otherwise ask.

**Action arguments:** `move{direction | room}`, `take{item}`, `drop{item}`, `use{item, target?}`, `talk{npc, message}`, `trade{npc, item, mode}`, `look{target?}`, `inventory{}`. Move keeps whichever the player expressed.

**Reason codes:** `no_exit`, `locked`, `not_here`, `not_portable`, `inventory_full`, `not_held`, `not_in_stock`, `insufficient_coins`, `npc_not_here`, `no_effect`, `unknown_item`.

**Locks:** moving through a locked exit fails, even with the key, until the key is used once. Unlocked exits are stored internally, not in the public `flags`.

**Trading:** an item sold to the shopkeeper joins the stock at its listed value. The buy-back price is half of that value, rounded down. Every item therefore has one location at all times, apart from consumed items.

**Narration**
- Rejections use templates for each reason code. For partial success, code appends the failure sentence to the narration of what did happen.
- At most 2 model calls per turn. A turn with `talk` uses the shopkeeper prompt as its narrator call. Only this call sees the player's message, and its output cannot change state.
- The guard rejects empty or JSON-like text, mentions of items outside the facts, and false prices, discounts or gifts. Rejected text is replaced by a template. The guard cannot catch every false statement, so failures are measured and reported.

**Failures**

| Case | Response |
|---|---|
| Parser or narrator call unreachable or timed out | 503, nothing saved |
| Parser output invalid after one retry, or no time to retry | 200, asks the player to rephrase, no actions |
| Narrator replies with unusable text | 200, template narration |
| Too little time left to start the narrator call | 200, template narration |
| Input is not a game action | 200, no actions, template reply |
| Malformed JSON or missing fields | 400 `{"error": ...}` (override FastAPI's 422) |

One deadline covers both calls and the retry. `TURN_DEADLINE_S` defaults to 28 so the response stays under 30 seconds. It can be raised for a slow laptop, and any change is reported with the eval results.

**Model thinking:** request it off (`reasoning_effort: "none"`), also strip `<think>` blocks and ignore separate reasoning fields. If the server rejects an optional field, retry without it. Request schema-constrained JSON, and always validate the result in code. Phase 0 tests all of this on the real model.

**Other:** `/api/health` reports the app is ready (world and database loaded) without calling the model. Debug data comes from a separate `GET /api/debug/{session_id}`, so the three graded response shapes do not change. For each turn it and the log record the input, model input, raw model output, parsed actions, validation results, and model and engine timings. The app runs on port 8000 with the UI at `/`. `POST /api/save` and `POST /api/load` give one save slot per session. One server worker with a per-session lock.

**Environment variables:** `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, `MOCK_LLM`, `TURN_DEADLINE_S`, `WORLD_PATH`, `DB_PATH`, `LOG_PATH`, `PORT`.

## 8. Testing and evals

- Unit tests cover valid and invalid exits, locks with and without keys, inventory limit, conservation, health and coin bounds, trading, win and loss, resolver ambiguity, API errors and no state change on 503. No model is needed.
- `make eval` drives the running app through `/api/turn` and writes `eval_results.json` in the brief's format: action accuracy, rule violations, state match, walkthrough result, latency p50 and p90, and first 10 against last 10 turns of a 60-turn session.
- Extra cases in `eval/`: prompt injection, haggling, absent items, pronouns, ambiguity, long input, nonsense.
- Mock results are never reported as model results. The hardware field states the real laptop.

## 9. Documents and honesty

`README.md`, `BRIEF.md`, `DECISIONS.md` (5 to 10 decisions, including the missing kit and the thinking choice) and `AI_LOG.md`. The AI log states what the AI wrote, how it was checked, at least one real AI mistake and the real hours. Commits happen at the end of each phase with real timestamps.

## 10. Left to the builder

Exact room layout, the remaining room and item names, effect values, prompt wording, template text, UI styling and file-level code structure.

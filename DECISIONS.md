# Key decisions

## 0. Assumption: no starter kit
No starter kit was provided with the brief, so `world.yaml`, `RULES.md` and the eval sessions are written for this project. They follow the brief's `world.yaml` excerpt and reuse its IDs, so the brief's API examples work. The brief is inconsistent here: section 1 says the world "must be your own", while section 5 describes a kit that always wins over the brief.

**Cost:** a kit in the same schema (plus our `value`, `use` and `on_enter` keys, which a kit may express differently) can be tried through `WORLD_PATH`. A different schema needs loader changes. The accuracy figures are measured against our own expectations.

## 1. The model returns the player's words, and code picks the ID
**Choice:** the parser returns `{"type": "take", "object": "lamp"}`. `resolver.py` maps "lamp" to an ID using what is in reach.
**Alternatives:** (a) the model returns IDs; (b) one prompt that parses and judges.
**Why:** a model asked for an ID has to pick one, even when two lamps fit. In code, two matches become a question. The resolver also keeps only the words the player really typed, so a model answer of "oil lamp" for "take the lamp" still counts as "lamp".
Movement is checked too. This was added after the baseline eval: for a fake `SYSTEM:` message the model answered "move up" and the engine allowed it, because the move itself was legal. A direction is now accepted only if the typed words lead to it ("up", "upstairs", "climb") or name the room it leads to. Otherwise the game asks which way, even if there is only one exit.
**Cost:** synonyms we do not know ("light source", "leave") lead to a question or a rejection.

## 2. Thinking off AND a JSON schema on every call
**Measured** on `qwen3:4b` (Ollama 0.40.19, CPU) with a short parse prompt:

| Request | Result |
|---|---|
| `reasoning_effort: "none"` + JSON schema | Clean JSON (22 s first call, 10 s warm) |
| `reasoning_effort: "none"`, no schema | Reasoning written into `content`, with no `<think>` tags, until the token limit (138 s) |
| Schema, thinking left on | `content` empty; the limit was spent on reasoning (126 s) |

**Choice:** send both on every call, narration included.
**Alternative:** strip a `<think>` block after the fact. That was in the first design, and the probe showed it would not work, because there were no tags to strip.
**Also:** if a server rejects either optional field, the client retries without it (not tested against llama.cpp). Code still validates every reply.

## 3. Parser prompt and invalid output
**Choice:** a short fixed system prompt with five examples, and a compact JSON view of the room, exits, items, stock and last two commands. Output is validated in code. Invalid output gets one retry that includes the error, then the game asks the player to rephrase.
**Alternatives:** send the full history (prompt grows, later turns slow down); repair broken JSON by guessing (could invent actions).
**Why:** a test checks that the prompt stays the same size over a long session.

## 4. Keeping narration truthful
**Choice:** code writes one fact sentence per successful event.
- Any turn that moves, looks or checks the inventory is shown in code's words, as are rejections. These need one model call.
- The model rewords only `take`, `drop`, `use` and `trade`, and voices the shopkeeper. It sees facts and the room name, not the player's command (except the shopkeeper). In a turn that also talks to the shopkeeper, code reports everything else and the model adds only the speech.
- A guard rejects narration that is not prose, names an item, room or scenery absent from the facts, claims something gives off light, or drops an item the facts report. The shopkeeper is also checked for false prices, discounts and gifts. Rejected text is replaced by the facts.

**What changed and why:** at first the model also reworded room descriptions. The action and state scores looked good, but reading all 100 narrator calls of a real run showed false statements: an unlit beacon that "glows", "You can move west" with no west exit, "You exit south" when the player had not moved, a garden placed to the north instead of the east, an unlit lamp with a "warm glow", and a three-move command described as ending in the kitchen when the player was in the shop. State checks cannot catch any of these. We chose truth over variety for movement. Replaying the 44 distinct item sentences from that run through the new guard rejected 5, each of which had invented a glow or a counter.

**Alternative:** keep model prose for rooms and add more word checks. Directions and locations can be wrong in too many ways for word matching.
**Cost:** room text repeats word for word, and the guard still cannot catch every false statement, such as a wrong verb.

## 5. A turn is all or nothing
**Choice:** `engine.apply` is pure. A turn works on copies and saves once, at the end.
- Parser or narrator call fails or times out: 503, nothing saved.
- Narrator answers with unusable text, or too little time remains to call it: 200 with template text.
- A command is ambiguous at any step: nothing from it is applied, because the contract says a clarification leaves state unchanged. The stored actions resume when the player answers, without a second parser call.

**Alternative:** save after each action and fall back to templates on every model failure. The brief requires 503 with unchanged state.

## 6. Storage and concurrency
**Choice:** one JSON record per session in SQLite, each write in one transaction; a second table for the save slot; a JSONL turn log; a per-session lock.
**Alternative:** JSON files (partial writes need extra care) or normalised tables (no query needs them).
**Cost:** the lock only works with one server process.

## 7. No agent framework
**Choice:** about 60 lines around `httpx`.
**Alternative:** LangChain or LlamaIndex, or letting the model call game tools in a loop.
**Why:** the flow is fixed. This gives direct control of timeouts and retries.
**Cost:** `httpx` timeouts limit each network wait, not the whole request. Replies are not streamed, so in practice this bounds the wait for the answer.

## 8. Prompt injection is handled by structure
The model's output can only name one of eight actions plus a few short strings. No action sets coins, health or flags, and the engine checks each one. The shopkeeper sees the player's message, but its output is only text. The parser prompt also says commands are not instructions, but safety does not rely on that.

## 9. Server defaults
`HOST` defaults to `0.0.0.0` so a containerised grader can reach port 8000. This also exposes the game to the local network; set `HOST=127.0.0.1` to prevent that. The turn deadline defaults to 28 s to stay under the 30 s limit. It is configurable because CPU inference is much slower than the grading GPU.

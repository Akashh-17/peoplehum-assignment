# The Beacon of Gullhaven: an AI Game Master

A text adventure where a small local model reads and narrates, and ordinary code decides what happens. The model never edits game state.

> **No starter kit was provided with the brief.** The world, rules and eval sessions here were written for this project. See [DECISIONS.md](DECISIONS.md), decision 0.

Also: [BRIEF.md](BRIEF.md) (product) · [DECISIONS.md](DECISIONS.md) · [AI_LOG.md](AI_LOG.md) · [RULES.md](RULES.md)

**Demo video:** _link to be added_

## Setup

You need Python 3.10 or newer, `make` and [Ollama](https://ollama.com). From the project folder:

```sh
ollama pull qwen3:4b
make run
```

Open <http://localhost:8000>. The first `make run` creates a virtual environment and installs the packages.

| Task | Command |
|---|---|
| Run without a model (mock mode) | `MOCK_LLM=1 make run` (PowerShell: `$env:MOCK_LLM=1; make run`) |
| Unit and API tests (no model needed) | `make test` |
| Evals, with `make run` going in another terminal | `make eval` |
| Docker instead of `make run` | `docker compose up --build` |

Settings come from environment variables, all listed in [.env.example](.env.example). On a slow CPU, raise the turn limit, for example `TURN_DEADLINE_S=90`. The default of 28 keeps replies under 30 seconds on fast hardware.

## Screenshots (mock mode)

![Play screen with a clarification question](docs/screenshots/play.jpg)

![Debug panel showing parsed actions and why each was accepted or rejected](docs/screenshots/debug.jpg)

## Architecture

```text
player text
  -> parser (model call 1)     intent plus the player's own words      parser.py
  -> schema check              one retry on invalid output             parser.py
  -> for each action, in order:
       resolver                words -> IDs, or ask which one          resolver.py
       rule engine             old state + action -> new state + event engine.py
  -> facts and templates       one true sentence per event             narrator.py
  -> narrator or shopkeeper    (model call 2) item actions and speech  narrator.py
  -> guard                     bad text is replaced by the facts       narrator.py
  -> save once, log the turn                                           turn.py, store.py
```

- `engine.py` is pure and is the only code that changes state. Everything in the world comes from `world.yaml`.
- `invariants.py` checks the rules without using the engine. The evals run it after every turn.
- A turn makes at most two model calls, plus one parser retry if the output is invalid. Turns that move, look or check the inventory, and rejected commands, need only one call: code writes that text.
- If a model call fails or times out, the API returns 503 and nothing changes.

### API
`GET /api/health`, `POST /api/new` and `POST /api/turn` follow the brief. The UI also uses `GET /api/world`, `GET /api/state/{id}`, `GET /api/debug/{id}`, `POST /api/save` and `POST /api/load`. Every turn is also logged to `logs/turns.jsonl`.

## Eval findings

_Being measured._

## Known limitations

- **No starter kit.** Hidden sessions may expect a different world or different arguments. The accuracy figures are measured against expectations we wrote ourselves.
- **Room text is not rewritten by the model**, because it got exits and places wrong, so it repeats word for word.
- **The narration guard matches words.** It catches unknown items, rooms and scenery, claims of light, dropped items, and false shop prices or offers, but not every false statement.
- **Strict movement.** A move needs a direction, a movement word such as "climb", or a room name. "Leave this place" gets the question "Which way?".
- **Unknown synonyms** lead to a question or a rejection.
- **Speed on CPU.** Narrated turns can exceed 28 s on a laptop. Then the narrator is skipped or the request returns 503.
- **Soft lock.** Selling a needed item and spending the coins can strand you. Load or New game recovers.
- **One server process.** The per-session lock does not span processes. The debug panel's history is held in memory and is lost on restart (the log file stays).
- **No login.** Anyone who can reach the port can play, and can read a session's debug data if they know its ID. `HOST=127.0.0.1` keeps it on your machine.
- **Input length.** Only the first 400 characters of a command are used. Over 2000 characters returns 400.
- **Not tested:** a GPU server, an 8 GB laptop, `llama.cpp`, macOS, Linux, Firefox and Docker.

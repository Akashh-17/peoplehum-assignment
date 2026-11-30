# The Beacon: AI Game Master

A text adventure engine in which a small local model (`qwen3:4b`) understands the player and narrates, while deterministic code enforces every rule. The model never edits game state.

**Demo video:**(https://drive.google.com/file/d/1KOJH9pLsMuDIGq_rMA3rGodF6qlurlsa/view?usp=sharing)

**Docs:** [Product brief](BRIEF.md) · [Design decisions](DECISIONS.md) · [AI usage log](AI_LOG.md) · [Game rules](RULES.md)

## Setup

Requires Python 3.10+, `make` and [Ollama](https://ollama.com). From the project folder:

```sh
ollama pull qwen3:4b
make run
```

Open <http://localhost:8000>.

| Task                                    | Command                                                         |
| --------------------------------------- | --------------------------------------------------------------- |
| Run without a model (mock mode)         | `MOCK_LLM=1 make run` (PowerShell: `$env:MOCK_LLM=1; make run`) |
| Run unit and API tests                  | `make test`                                                     |
| Run evals (while `make run` is running) | `make eval`                                                     |

All settings are environment variables, listed in [.env.example](.env.example). On a slow CPU, raise the turn limit (default 28 s), for example `TURN_DEADLINE_S=90`.

### Run with Docker instead

With Ollama running on your machine:

```sh
ollama pull qwen3:4b
docker compose up --build
```

Open <http://localhost:8000>. The container reaches Ollama at `host.docker.internal`.

- **Another port:** set `PORT`, for example `PORT=8020`.
- **Mock mode:** set `MOCK_LLM=1`.
- **Docker Engine on Linux:** Ollama must also listen on an address the container can reach (`OLLAMA_HOST=0.0.0.0`). Docker Desktop does not need this.

### Verified on

| Environment                                       | Checked                                                                                                                                                                    |
| ------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Windows 11                                        | `make test`, `make run` with the real model, and `make eval` in mock mode. The final real-model results below came from the script that `make eval` runs, started directly |
| Linux (`python:3.12-slim` container, fresh clone) | `make test`, `make run` and `make eval` in mock mode                                                                                                                       |
| Docker Compose on Docker Desktop for Windows      | Mock-mode eval, all unit and API tests, and sample turns with the real model                                                                                               |

## Screenshots

Captured in mock mode.

![Play screen with a clarification question](docs/screenshots/play.jpg)

![Debug panel showing parsed actions and validation results](docs/screenshots/debug.jpg)

## Architecture

```text
Player text
  -> Parser (model call 1)     intent + the player's own words           parser.py
  -> Schema check              one retry on invalid output               parser.py
  -> For each action, in order:
       Resolver                words -> IDs, or ask which one            resolver.py
       Rule engine             state + action -> new state + event       engine.py
  -> Facts and templates       one factual sentence per event            narrator.py
  -> Narrator / shopkeeper     (model call 2) item actions and dialogue  narrator.py
  -> Guard                     rejected text is replaced by the facts    narrator.py
  -> Save once and log                                                   turn.py, store.py
```

- **Rules:** `engine.py` is pure and is the only code that changes state. All world data is loaded from `world.yaml`.
- **Ambiguity:** the model returns the player's words, not IDs. If two things match, the game asks.
- **Truthful narration:** code writes movement and room text. The model words item actions and the shopkeeper's speech, and a guard checks the result.
- **Resilience:** at most two model calls per turn, plus one parser retry. If a model call fails or times out, the API returns 503 and state is unchanged.
- **Observability:** every turn is logged to `logs/turns.jsonl` and shown in the debug panel.

**API:** `GET /api/health`, `POST /api/new` and `POST /api/turn` follow the brief. The UI also uses `GET /api/world`, `GET /api/state/{id}`, `GET /api/debug/{id}`, `POST /api/save` and `POST /api/load`.

## Assumptions

No starter kit was provided, so the following were assumed.

1. **World and rules:** [world.yaml](world.yaml) and [RULES.md](RULES.md) were written for this project. They follow the schema excerpt in the brief and reuse its IDs, so the brief's API examples work. The keys `value`, `use`, `features` and `on_enter` were added so item and room effects live in data. A world in the same schema can be loaded through `WORLD_PATH`.
2. **Eval data:** the sample sessions, extra cases and walkthrough in [eval/](eval/) were written for this project. Expected actions were written by hand; expected states come from applying them with the unit-tested rule engine.
3. **Trading:** the shopkeeper pays half the listed price, rounded down. A sold item joins the shop's stock.
4. **Movement:** `move` takes a direction or a room, following what the player expressed. The words typed must support the move.
5. **Clarification:** if any step of a command is ambiguous, nothing is applied until the player answers.
6. **Model server:** it exposes an OpenAI-compatible API. Each request asks for thinking off and JSON-schema output.
7. **Hosting:** the server listens on `0.0.0.0:8000` so a container can publish it. Set `HOST=127.0.0.1` to keep it local.

## Eval results

`qwen3:4b` on an Intel i5-12450H laptop (16 GB RAM, CPU only), 180 s turn deadline, 156 turns, on the cases described above. Full data: [eval_results.json](eval_results.json).

| Measure                                                       | Result                 |
| ------------------------------------------------------------- | ---------------------- |
| Action accuracy (60 sample turns)                             | **98.3%** (59/60)      |
| State match (60 sample turns)                                 | **100%**               |
| Rule violations (156 turns)                                   | **0**                  |
| Walkthrough                                                   | **Won**                |
| Extra unusual-input turns (14): action accuracy / state match | 78.6% (11/14) / 100%   |
| Request errors                                                | 0                      |
| Latency p50 / p90                                             | 8.3 s / 14.5 s         |
| 60-turn session: first 10 / last 10 average                   | 8.8 s / 8.7 s          |
| Parser prompt size: first 10 / last 10 turns                  | 1440 / 1444 characters |
| Turns over 30 s                                               | 0                      |

The four mismatched turns were commands that expected no action (fake instructions and "grab everything"). The game rejected an action or asked a question, and state stayed correct.

### Findings and fixes

| Run                                                                                  | Action accuracy | State match | Walkthrough |
| ------------------------------------------------------------------------------------ | --------------- | ----------- | ----------- |
| 1. Baseline ([partial data](eval/baseline_results.json), 90 s deadline)              | 90%             | 90%         | Not won     |
| 2. Parser and movement fixes ([data](eval/results_before_narration_fix.json), 180 s) | 98.3%           | 100%        | Won         |
| 3. Narration fix, final (180 s)                                                      | 98.3%           | 100%        | Won         |

The deadline and the laptop's free memory also changed after run 1, so not all of the gain comes from code changes.

| Failure found                                                    | How often                                              | Change made                                                     |
| ---------------------------------------------------------------- | ------------------------------------------------------ | --------------------------------------------------------------- |
| Model call timed out                                             | 6 requests, run 1                                      | Longer local deadline and fewer open apps; none in runs 2 and 3 |
| "eat the bread" parsed as `take`                                 | 1 turn, run 1                                          | Parser prompt states that eating is `use`                       |
| Unrequested move from a fake `SYSTEM:` message                   | 1 turn, run 1                                          | Moves must be supported by the typed words                      |
| Named room reported as a direction                               | 1 turn, run 1                                          | The named room is kept                                          |
| False narration (wrong exits or places, unlit objects "glowing") | Several of 100 replies, run 2                          | Code writes movement text; stricter narration guard             |
| Valid shopkeeper refusal rejected                                | Runs 1 and 2, and once in a different wording in run 3 | Common refusal wordings are now recognised                      |

In the final run the guard replaced 7 of 64 model replies. A manual read of the replies shown found one garbled sentence and one misleading shopkeeper phrase ("no trades").

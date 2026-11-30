# AI Game Master: Phased Build Plan

This is the plan as approved before coding. Design: [DESIGN.md](DESIGN.md). Target: about 3 hours of build time (the phases add up to 3 h 10 min), then submission. The times are estimates. Model speed on this laptop has not been measured.

Each phase ends only when its exit check passes, followed by a commit.

## Phase 0: Setup and model check (20 min)

- `git init`, `.gitignore`, `.gitattributes` (LF line endings for the Makefile), folder layout, dependencies.
- Confirm Ollama is running with `qwen3:4b`, and that `make` is available (directly or through WSL).
- Send test requests through `/v1/chat/completions`: schema-constrained JSON, thinking off, and the time per call.

**Exit check:** we know whether JSON output works, whether thinking turns off and how long one call takes.

**Decision point:** if calls are too slow to finish the evals in time, develop with `qwen3:1.7b` and run the final eval on `qwen3:4b` in the background.

## Phase 1: World and rule engine (45 min)

- `world.yaml`, `RULES.md`, walkthrough.
- Loader, state, engine, invariant checker.
- Unit tests written before each rule.

**Exit check:** tests pass with no model, and the walkthrough actions win the game through the engine. Covers FR-1, FR-3, FR-5, FR-6, FR-11, NFR-1.

## Phase 2: Language layer and API (45 min)

- Resolver and clarification handling.
- Mock and real model clients, parser, narrator, guard, templates.
- SQLite store, turn log, the 3 graded endpoints, error shapes, save and load, debug endpoint.

**Exit check:** contract tests pass in mock mode, a failed model call leaves state unchanged, and a few real model turns work. Covers FR-2, FR-4, FR-7 to FR-10, FR-13 to FR-15, NFR-2, NFR-4, NFR-7.

## Phase 3: Evals (30 min, plus model run time)

- 5 sample sessions, a 60-turn session and unusual-input cases, with expected results written before running the model.
- `make eval` runner and report.
- First real run. Group failures by cause and fix the largest group. Run again.

**Exit check:** `eval_results.json` holds real measured numbers, with rule violations at 0. Any violation is fixed before moving on. A long run continues in the background during Phase 4.

## Phase 4: Web UI (25 min)

- Play screen, state panel (inventory shown as n / 5), debug panel, New, Save and Load.
- All states from section 10 of the brief: first load with clickable examples, waiting with elapsed time, rejected, clarification, error with retry, won or lost.
- Labels, focus return, keyboard use.

**Exit check:** every state is checked in the browser in mock mode at 1280 px. Covers FR-12.

## Phase 5: Hardening and documents (25 min)

- Timeouts and odd inputs.
- `make run`, `make test`, `make eval`, Docker Compose, `.env.example`.
- `README.md` (setup in 5 commands or fewer, screenshots, limitations, failure types with counts and what changed), `BRIEF.md`, `DECISIONS.md`, `AI_LOG.md`.
- Final eval run on the final code, then a fresh-clone test.

**Exit check:** the "Before you submit" list in section 2 of the brief passes, apart from the video.

## Phase 6: Submission (candidate, outside the 3 hours)

- Record the video (30 s product, 90 s play, 60 s architecture, evals and next change). Add its link to the README and commit.
- Zip as `firstname-lastname.zip`, including `.git`, excluding `.env`, virtual environments and other build output. Check it is under 25 MB.
- Check the video link in a private window, then upload.
- Check that the GitHub profile on the application is up to date. Do not post the solution publicly.

## If time runs short

Cut in this order: UI styling, then extra eval cases beyond the core set, then Docker Compose (only if `make run` is verified).

Never cut: the rule engine and its tests, the API contract, real eval numbers, the 4 documents and the fresh-clone test. If a requirement is dropped or unverified, the README says so.

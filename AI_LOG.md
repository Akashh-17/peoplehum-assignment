# AI usage log

## Tools and what they did

| Tool | Used for |
|---|---|
| Claude Code (Claude Sonnet 5.5) | Analysed the brief, proposed three approaches, wrote the design and phased plan, then wrote the code, tests, game world, eval cases, UI and first drafts of these documents. Ran the tests, model probe, browser checks and evals |
| `qwen3:4b` (runtime only) | Parsing commands and narrating inside the app |

**My part:** I chose approach C (the model returns the player's words and code resolves IDs), set the scope and time target, approved the design and plan, and installed Ollama, the model and `make`.

**What I checked myself:** _TO FILL IN before submitting: what you ran, read, changed or tested._

## Example prompts
These are prompts I gave Claude Code, shortened where marked:

1. "Analyse the task completely and explain me what it is, how should we approach it, what tech stack to use. […] if I get selected further I should be able to justify the engineering decisions made throughout."
2. "They havent provided any starter kit so we have to proceed with whatever is present in the doc. And yes I liked the option C approach. Plan the project in phases. […]"
3. A pasted terminal session showing `ollama : The term 'ollama' is not recognized`, which led to finding that the open terminal had a stale PATH.
4. "Approved amd downloaded, start"

## When the AI was wrong, and how it was caught

1. **World loader counted prices as items.** It passed the shop's `{iron_key: 4, matches: 2}` dictionary to `Counter.update`, which treats values as counts. The loader's own check then reported "item iron_key placed 4 times", and 71 tests failed with that error. Fix: count the keys only.
2. **The design's thinking backup did not work.** The design said to strip `<think>` blocks if thinking could not be turned off. A probe of the real model, run before the model code was written, showed reasoning written as ordinary text with no tags when no schema was sent. Fix: send a schema on every call (see DECISIONS.md, decision 2).
3. **A wrong eval label.** The AI labelled "buy the matches" as `insufficient_coins` when the player had exactly 2 coins. The session builder cross-checks hand-written labels against the engine and refused to build.
4. **A muddled test.** A first API test expected a clarification question for input that was not ambiguous. The AI noticed this before running it and replaced it.
5. **A design gap the real model exposed.** The AI chose not to check movement against the player's words. In the baseline eval the model turned a fake `SYSTEM:` message into "move up", which moved the player. Caught by comparing eval results with the expected state; fixed with tests.
6. **An over-eager guard.** The shopkeeper guard rejected "No discounts, no deals" as an offer. Caught by reading the turn log during the eval.
7. **A test that kept the bug.** While fixing item 5, the AI first wrote a test allowing a move when a room had one exit, which was the exact failing case. It noticed before writing the fix and reversed the test.
8. **Passing scores hid false narration.** The AI let the model reword room descriptions. A run with a 100% state match still said an unlit beacon "glows" and listed an exit that does not exist. Caught by reading every narrator reply against its facts. Fixed by having code write movement text and tightening the guard.
9. **`make run` failed on the working folder.** The AI built `.venv` with Python 3.12, then wrote a Makefile that ran the system's Python 3.14 over the same folder, so a package compiled for 3.12 could not be imported. The AI's fresh-clone test had no old `.venv`, so it missed this. Caught when the candidate ran `make run`. Reproduced in a copy, then fixed with `venv --clear`.

## How the code was checked
- Engine, resolver and API tests were written before the code and seen to fail first (at the start, as missing modules). Tests for later fixes also failed first. The tests for the model client were added after it was written. The model is replaced by a scripted fake in tests.
- Every model sentence shown in the final eval run was read against its facts by the AI.
- The UI states were exercised in a browser in mock mode.
- The evals run against the real model through the HTTP API, with a rule checker that does not use the engine.

## Hours
_TO FILL IN with your real total, including reading, setup, checking, the video and submission. Commit timestamps in `.git` show when each phase was committed._

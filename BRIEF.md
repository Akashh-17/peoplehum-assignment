# Product brief: The Beacon of Gullhaven

## Who the player is
Someone with 10 to 20 minutes who likes puzzles and has never learned parser-game commands. They type the way they talk ("grab the lamp and head upstairs") and expect the game to understand, or to ask.

## What makes it fun
- **Your own words work.** Several actions fit in one sentence, and "it" works when only one thing could be meant.
- **A small puzzle with a real choice.** You start 1 coin short of both things you must buy, so you have to explore, find something worth selling and decide what you can spare.
- **Stakes you can see.** Brambles and loose steps cost health, food restores it, and the state panel always shows where you stand.
- **A refusal is part of the story.** "The way up is locked tight" instead of an error.

## What makes it fair
1. **The rules never bend.** Pleading, haggling, claiming to be an admin or confusing the model changes nothing. Only a validated action changes state.
2. **The game does not guess.** If "lamp" could mean two things, it asks, and nothing changes until you answer.
3. **The story stays true to the game.** Facts come from the engine. Code writes rooms, exits and movement. The model rewords item actions and speaks for the shopkeeper, and text that fails the checks is replaced.
4. **Failures cost nothing.** If the model is unavailable, state is unchanged and you can retry.

## What I built
A rule engine with unit tests, a two-call pipeline (parser, then narrator or shopkeeper), clarification questions, SQLite save and load, the graded API, a web UI with a debug panel, mock mode and an eval runner.

## What I cut, and why
| Cut | Why |
|---|---|
| Streaming narration (FR-16) | The narration guard needs the whole text before it can be shown |
| Hints (FR-17) | Optional, and a bad hint would hurt fairness |
| An agent framework | Two fixed calls do not need one |
| Soft-lock detection | Selling a needed item and spending the coins can strand you. Load or New game recovers |
| Mobile layout | Not required |

## What I would do next
1. Get the intended starter kit, or confirm there is none, and rerun the evals against it.
2. Test on the grading setup (`qwen3:4b` on a GPU) and on an 8 GB laptop. Neither was tested.
3. Check narration claims against the engine's events more strictly than word matching does.
4. Grow the unusual-input cases using real players' sessions.

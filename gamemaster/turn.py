"""One turn: parse, resolve and apply each action, narrate, then decide what to keep.

`play_turn` never saves anything. It returns the new record, and the caller saves it
only if the whole turn succeeded. A model failure raises, so nothing changes.
"""

import copy
import json
import time
from dataclasses import dataclass

from . import narrator, parser
from .engine import GameState, apply
from .resolver import Ambiguous, match_reply, resolve
from .world import World

MIN_PARSE_RETRY_S = 5.0
MIN_NARRATE_S = 4.0
MAX_INPUT_CHARS = 400
# The model rewords only these. Movement, `look` and `inventory` carry exits, items and
# places that must be exact, so code writes them. Real-model runs got them wrong.
MODEL_NARRATED = {"take", "drop", "use", "trade"}
CHAT_KEPT = 2  # shopkeeper exchanges remembered, so the prompt stays small


def new_record(state: GameState) -> dict:
    return {"state": state.to_dict(), "pending": None, "referents": [], "history": [], "chat": []}


@dataclass
class Turn:
    response: dict
    record: dict
    debug: dict


class _Run:
    def __init__(self, world: World, llm, deadline_s: float):
        self.world, self.llm = world, llm
        self.deadline = time.monotonic() + deadline_s
        self.calls: list = []

    def remaining(self) -> float:
        return self.deadline - time.monotonic()

    def call(self, task, messages, schema) -> str:
        entry = {"task": task, "messages": messages, "output": None, "ms": 0, "note": None}
        self.calls.append(entry)
        started = time.monotonic()
        try:
            entry["output"] = self.llm.complete(task, messages, schema, max(self.remaining(), 0.1))
        except Exception as error:
            entry["note"] = str(error)
            raise
        finally:
            entry["ms"] = round((time.monotonic() - started) * 1000)
        return entry["output"]

    def parse(self, command, state, history) -> list | None:
        """Ask for actions, retrying once with the error if the output is invalid."""
        messages = parser.messages_for(command, state, self.world, history)
        for attempt in range(2):
            if attempt and self.remaining() < MIN_PARSE_RETRY_S:
                return None
            reply = self.call("parse", messages, parser.SCHEMA)
            try:
                return parser.validate(reply)
            except ValueError as error:
                self.calls[-1]["note"] = f"invalid output: {error}"
                messages = [
                    *messages,
                    {"role": "assistant", "content": reply[:500]},
                    {"role": "user", "content": json.dumps({"command": command, "error": str(error)})},
                ]
        return None


def play_turn(record: dict, text: str, world: World, llm, deadline_s: float) -> Turn:
    run = _Run(world, llm, deadline_s)
    started = time.monotonic()
    record = copy.deepcopy(record)
    state = GameState(**record["state"])
    text = text.strip()[:MAX_INPUT_CHARS]

    def finish(narration, actions=(), clarify=False, new_state=state, note=None):
        record["state"] = new_state.to_dict()
        response = {
            "narration": narration,
            "actions": list(actions),
            "needs_clarification": clarify,
            "state": new_state.public(),
        }
        total = round((time.monotonic() - started) * 1000)
        model = sum(c["ms"] for c in run.calls)
        debug = {
            "input": text,
            "model_calls": run.calls,
            "actions": response["actions"],
            "needs_clarification": clarify,
            "note": note,
            "timings_ms": {"total": total, "model": model, "engine": total - model},
        }
        return Turn(response, record, debug)

    if state.status != "playing":
        return finish("The game is over. Start a new game to play again.")

    pending, record["pending"] = record["pending"], None
    choice = match_reply(text, pending["candidates"], world) if pending else None
    if choice:
        # The answer to our question: resume the stored command without re-parsing it.
        wanted, command, pins = pending["actions"], pending["command"], pending["pins"]
        pins.setdefault(str(pending["index"]), {})[pending["slot"]] = choice
    else:
        wanted, command, pins = run.parse(text, state, record["history"]), text, {}
    if wanted is None:
        return finish(narrator.REPHRASE, clarify=True, note="parser output invalid")
    record["history"] = (record["history"] + [command])[-2:]
    if not wanted:
        return finish(narrator.NOT_AN_ACTION, note="no game action found")

    # Work on a copy: `current` replaces `state` only if no question is needed.
    current, events, facts, results = state, [], [], []
    for index, raw in enumerate(wanted):
        outcome = resolve(
            raw, current, world, text=command, referents=record["referents"], pins=pins.get(str(index), {})
        )
        if isinstance(outcome, Ambiguous):
            if outcome.candidates:
                record["pending"] = {
                    "actions": wanted, "command": command, "pins": pins, "index": index,
                    "slot": outcome.slot, "candidates": list(outcome.candidates),
                }
            return finish(outcome.question, clarify=True, note="ambiguous: nothing was changed")
        current, event = apply(current, outcome, world)
        events.append(event)
        results.append(
            {"type": outcome.type, "args": outcome.args, "valid": event.ok, "reason": event.reason}
        )
        if event.ok:
            facts.append(narrator.fact(event, current, world))
        if not event.ok or current.status != "playing":
            break

    mentioned = [e.action.args.get(k) for e in events for k in ("item", "target")]
    record["referents"] = list(dict.fromkeys(m for m in mentioned if m in world.items)) or record["referents"]
    skipped = bool(events) and not events[-1].ok and len(events) < len(wanted)
    chat = record.setdefault("chat", [])
    narration, note = _narrate(run, command, events, facts, current, chat, skipped)
    return finish(narration, results, new_state=current, note=note)


def _narrate(run: _Run, command: str, events: list, facts: list, state: GameState, chat: list, skipped: bool):
    world = run.world
    failed = next((e for e in events if not e.ok), None)
    talked = any(e.ok and e.action.type == "talk" for e in events)
    facts = [f for f in facts if f]
    story, note = " ".join(facts), None

    done = {e.action.type for e in events if e.ok}
    needs_model = talked or bool(done and done <= MODEL_NARRATED)
    if needs_model and run.remaining() >= MIN_NARRATE_S:
        if talked:
            messages = narrator.shopkeeper_messages(command, facts, state, world, chat)
            text = narrator.read_narration(run.call("shopkeeper", messages, narrator.SCHEMA))
            note = narrator.guard_shopkeeper(text, facts, state, world)
        else:
            messages = narrator.narrator_messages(facts, state, world)
            text = narrator.read_narration(run.call("narrate", messages, narrator.SCHEMA))
            note = narrator.guard(text, f"{world.rooms[state.room].name} {story}", world)
            note = note or narrator.missing_items(text, story, world)
        if note:
            run.calls[-1]["note"] = f"guard rejected: {note}"
        else:
            # The shopkeeper only adds speech: what else happened stays in code's words.
            story = " ".join([*facts, text]) if talked else text
    elif needs_model:
        note = "no time left for the narrator, used the template"
    if talked and (note or not needs_model):
        story = " ".join([*facts, narrator.shopkeeper_line(state, world)])
    if talked:
        chat.append({"player": command[:200], "you": story[:300]})
        del chat[:-CHAT_KEPT]

    endings = []
    if failed:
        endings.append(narrator.rejection_text(failed, world))
    if skipped:
        endings.append(narrator.SKIPPED)
    if state.status == "won":
        endings.append(world.win_message)
    elif state.status == "lost":
        endings.append(world.lose_message)
    return " ".join(part for part in [story, *endings] if part), note

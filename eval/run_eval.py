"""Replay the eval sessions against a running app and write eval_results.json.

    make run      # in one terminal
    make eval     # in another
"""

import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gamemaster.invariants import check_public
from gamemaster.world import load_world

BASE = os.environ.get("EVAL_URL", "http://127.0.0.1:8000")
OUTPUT = Path(os.environ.get("EVAL_OUTPUT", ROOT / "eval_results.json"))
LONG_SESSION_TURNS = 60
# A loop that stays valid from the start room, so late turns do the same work as early ones.
LONG_LOOP = [
    "look around", "take the oil lamp", "go up", "what am I carrying?", "drop the oil lamp",
    "pick up the oil lamp", "examine the hearth", "head back down", "drop the oil lamp", "go north",
]


class Eval:
    def __init__(self):
        self.client = httpx.Client(base_url=BASE, timeout=300)
        self.world = load_world(os.environ.get("WORLD_PATH", ROOT / "world.yaml"))
        self.violations, self.latencies, self.errors, self.cases = [], [], [], []

    def new(self, session):
        response = self.client.post("/api/new", json={"session_id": session})
        response.raise_for_status()
        return response.json()["state"]

    def turn(self, session, number, text, before):
        """Play one turn, time it and check every returned state against the rules."""
        started = time.perf_counter()
        response = self.client.post("/api/turn", json={"session_id": session, "input": text})
        seconds = time.perf_counter() - started
        self.latencies.append(seconds)
        if response.status_code != 200:
            self.errors.append({"session": session, "turn": number, "status": response.status_code})
            return None, before, seconds
        body = response.json()
        for problem in check_public(self.world, before, body["state"], body["actions"]):
            self.violations.append({"session": session, "turn": number, "input": text, "problem": problem})
        return body, body["state"], seconds

    def scripted(self, path, group):
        state, current = None, None
        for line in path.read_text(encoding="utf-8").splitlines():
            case = json.loads(line)
            if case["session"] != current:
                current = case["session"]
                state = self.new(f"eval-{current}")
            body, state, seconds = self.turn(f"eval-{current}", case["turn"], case["input"], state)
            expected = case["expected"]
            got = None if body is None else {
                "actions": body["actions"],
                "needs_clarification": body["needs_clarification"],
                "state": body["state"],
                "narration": body["narration"],
            }
            actions_ok = got is not None and _shape(got["actions"]) == _shape(expected["actions"]) and (
                got["needs_clarification"] == expected["needs_clarification"]
            )
            state_ok = got is not None and _same_state(got["state"], expected["state"])
            self.cases.append(
                {
                    "group": group, "session": current, "turn": case["turn"], "input": case["input"],
                    "expected": expected, "got": got, "actions_match": actions_ok, "state_match": state_ok,
                    "pass": actions_ok and state_ok, "seconds": round(seconds, 2),
                }
            )
            print(f"{current} {case['turn']:>2} {'pass' if actions_ok and state_ok else 'FAIL'} "
                  f"{seconds:5.1f}s  {case['input'][:60]}", flush=True)

    def walkthrough(self):
        state = self.new("eval-walkthrough")
        log = []
        commands = [c for c in (ROOT / "eval" / "walkthrough.txt").read_text(encoding="utf-8").splitlines() if c]
        for number, text in enumerate(commands, 1):
            body, state, seconds = self.turn("eval-walkthrough", number, text, state)
            actions = body["actions"] if body else None
            log.append({"turn": number, "input": text, "actions": actions, "seconds": round(seconds, 2)})
            print(f"walkthrough {number:>2} {seconds:5.1f}s {state['room']:<13} {text}", flush=True)
        return state["status"] == "won", log

    def long_session(self):
        state, times = self.new("eval-long"), []
        for number in range(1, LONG_SESSION_TURNS + 1):
            text = LONG_LOOP[(number - 1) % len(LONG_LOOP)]
            _, state, seconds = self.turn("eval-long", number, text, state)
            times.append(seconds)
            print(f"long {number:>2} {seconds:5.1f}s  {text}", flush=True)
        return times


def _shape(actions):
    """Compare type and arguments. The free-text talk message is not compared."""
    return [(a["type"], {k: v for k, v in a["args"].items() if k != "message"}) for a in actions]


def _same_state(got, expected):
    def key(state):
        return {**state, "inventory": sorted(state["inventory"])}

    return key(got) == key(expected)


def _share(cases, field):
    return round(sum(c[field] for c in cases) / len(cases), 3) if cases else None


def _percentile(values, fraction):
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, round(fraction * (len(ordered) - 1)))], 2)


def main():
    run = Eval()
    try:
        info = run.client.get("/api/world").json()
    except httpx.HTTPError:
        raise SystemExit(f"No app at {BASE}. Start it first with `make run`.") from None

    def write(extra):
        samples = [c for c in run.cases if c["group"] == "sample"]
        extras = [c for c in run.cases if c["group"] == "extra"]
        results = {
            "model": info["model"],
            "mock": info["mock"],
            "hardware": os.environ.get("EVAL_HARDWARE", f"{platform.system()} {platform.machine()}"),
            "turn_deadline_s": info["turn_deadline_s"],
            "action_accuracy": _share(samples, "actions_match"),
            "rule_violations": len(run.violations),
            "state_match": _share(samples, "state_match"),
            **extra,
            "extra_cases": {"turns": len(extras), "action_accuracy": _share(extras, "actions_match"),
                            "state_match": _share(extras, "state_match")},
            "turns_played": len(run.latencies),
            "request_errors": run.errors,
            "violations": run.violations,
            "cases": run.cases,
        }
        OUTPUT.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        return results

    run.scripted(ROOT / "eval" / "sample_sessions.jsonl", "sample")
    write({"complete": False})
    run.scripted(ROOT / "eval" / "extra_sessions.jsonl", "extra")
    won, walkthrough_log = run.walkthrough()
    write({"complete": False, "walkthrough_won": won, "walkthrough": walkthrough_log})
    long_times = run.long_session()
    latency = {
        "p50": round(statistics.median(run.latencies), 2),
        "p90": _percentile(run.latencies, 0.9),
        "early_avg": round(statistics.mean(long_times[:10]), 2),
        "late_avg": round(statistics.mean(long_times[-10:]), 2),
        "turns_over_30s": sum(s > 30 for s in run.latencies),
    }
    results = write(
        {"complete": True, "walkthrough_won": won, "latency_s": latency, "walkthrough": walkthrough_log}
    )
    print(json.dumps({k: v for k, v in results.items() if k not in ("cases", "walkthrough")}, indent=2))


if __name__ == "__main__":
    main()

"""Rule-based stand-in for the model (MOCK_LLM=1).

Good enough to click through the UI and win the game. It is not a model, and its
results must never be reported as model accuracy.
"""

import json
import re

PATTERNS = [
    ("inventory", r"^(?:i|inv|inventory|what am i carrying.*)$"),
    ("look", r"^(?:l|look(?: around)?)$"),
    ("look", r"^(?:look at|look|examine|inspect) (?P<object>.+)$"),
    ("trade", r"^(?P<mode>buy|sell) (?P<object>.+?)(?: (?:from|to) .+)?$"),
    ("talk", r"^(?:talk to|talk with|ask|tell|greet) (?P<object>\w+).*$"),
    ("take", r"^(?:take|grab|get|pick up) (?P<object>.+)$"),
    ("drop", r"^(?:drop|leave|put down) (?P<object>.+?)(?: here)?$"),
    ("use", r"^(?:unlock) (?P<object>.+?)(?: with (?P<target>.+))?$"),
    ("use", r"^(?:use|eat|light) (?P<object>.+?)(?: (?:on|with) (?P<target>.+))?$"),
    ("move", r"^(?:go|walk|head|move|climb)(?: back)?(?: to)? (?P<object>.+)$"),
    ("move", r"^(?P<object>north|south|east|west|up|down|n|s|e|w|u|d)$"),
]


def parse_command(text: str) -> list[dict]:
    parsed = []
    for part in re.split(r"\s*(?:,|\band then\b|\bthen\b|\band\b)\s*", text.lower().strip(" .!?")):
        for kind, pattern in PATTERNS:
            found = re.match(pattern, part.strip(" .!?"))
            if found:
                parsed.append({"type": kind, **{k: v for k, v in found.groupdict().items() if v}})
                break
    return parsed


class MockLLM:
    model = "mock"

    def complete(self, task: str, messages: list, schema: dict, timeout: float) -> str:
        payload = json.loads(messages[-1]["content"])
        if task == "parse":
            return json.dumps({"actions": parse_command(payload["command"])})
        if task == "shopkeeper":
            return json.dumps({"narration": payload["fallback"]})
        return json.dumps({"narration": " ".join(payload["facts"])})

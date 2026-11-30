"""Turn the player's words into world IDs. The model never chooses an ID.

The parser returns the words used for each thing. This module matches them against
what is in reach, and reports ambiguity instead of guessing.
"""

import re
from dataclasses import dataclass

from .engine import DOOR_TARGET, Action, GameState
from .world import World

FILLER = {"the", "a", "an", "some", "my", "your", "this", "that", "of", "to", "on"}
REPLY_FILLER = FILLER | {"one", "please", "i", "mean", "meant", "just"}
PRONOUNS = {"it", "them", "that", "this", "those", "these", "one"}
DIRECTIONS = {"north", "south", "east", "west", "up", "down"}
DIRECTION_ALIASES = {
    "n": "north", "s": "south", "e": "east", "w": "west", "u": "up", "d": "down",
    "upstairs": "up", "upward": "up", "upwards": "up",
    "downstairs": "down", "downward": "down", "downwards": "down",
}
MOVEMENT_VERBS = {"climb": "up", "ascend": "up", "descend": "down"}
DOOR_WORDS = {"door", "gate", "lock"}
KEEPER_WORDS = {"shopkeeper", "keeper", "merchant", "seller", "vendor", "shop"}
VAGUE_NPC = {"", "him", "her", "them"}


@dataclass(frozen=True)
class Ambiguous:
    """The command cannot be resolved safely, so the player must be asked."""

    question: str
    slot: str = "object"
    candidates: tuple = ()


def tokens(text) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(text or "").lower().replace("_", " "))


def _singular(word: str) -> str:
    if word.endswith(("ches", "shes", "sses")):
        return word[:-2]
    if len(word) > 2 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _words(text, filler=FILLER) -> list[str]:
    return [_singular(w) for w in tokens(text) if w not in filler]


def _names(world: World, thing: str) -> list[list[str]]:
    """Every name a thing answers to, as word lists."""
    names = [thing]
    if thing in world.items:
        names.append(world.items[thing].name)
    if thing in world.rooms:
        names.append(world.rooms[thing].name)
    for room in world.rooms.values():
        if thing in room.features:
            names.append(room.features[thing].get("name", thing))
    if thing == world.shopkeeper.id:
        names += [world.shopkeeper.name, *KEEPER_WORDS]
    return [_words(name) for name in names]


def display_name(world: World, thing: str) -> str:
    if thing in world.items:
        return world.items[thing].name
    if thing in world.rooms:
        return world.rooms[thing].name
    return str(thing).replace("_", " ")


def match(mention: list[str], candidates, world: World) -> list[str]:
    """Best matches first by strength: exact name, then final noun, then partial."""
    if not mention:
        return []
    exact, head, partial = [], [], []
    for thing in dict.fromkeys(candidates):
        for name in _names(world, thing):
            if mention == name:
                exact.append(thing)
            elif set(mention) <= set(name):
                (head if mention[-1] == name[-1] else partial).append(thing)
            elif set(name) <= set(mention):
                partial.append(thing)
    return list(dict.fromkeys(exact or head or partial))


def match_reply(reply: str, candidates, world: World) -> str | None:
    """The one candidate a short answer such as 'the brass one' picks, if any."""
    said = set(_words(reply, REPLY_FILLER))
    if not said:
        return None
    picked = [c for c in candidates if any(said <= set(name) for name in _names(world, c))]
    return picked[0] if len(picked) == 1 else None


def resolve(raw: dict, state: GameState, world: World, *, text: str, referents: list, pins: dict):
    """Resolve one parsed action. Returns an Action or an Ambiguous question.

    `pins` holds IDs the player already chose when answering a question.
    """
    return _Resolver(raw, state, world, text, referents, pins).resolve()


class _Resolver:
    def __init__(self, raw, state, world, text, referents, pins):
        self.raw, self.state, self.world, self.pins = raw, state, world, pins
        self.text, self.referents = text, referents
        self.said = [_singular(w) for w in tokens(text)]
        self.room = world.rooms[state.room]

    def resolve(self):
        kind = self.raw["type"]
        if kind == "inventory":
            return Action(kind, {})
        return getattr(self, f"_{kind}")()

    # --- one method per action type ------------------------------------

    def _move(self):
        if "object" in self.pins:
            return Action("move", {"direction": self.pins["object"]})
        words = tokens(self.raw.get("object"))
        directions = [DIRECTION_ALIASES.get(w, w) for w in words]
        direction = next((d for d in directions if d in DIRECTIONS), None)
        if direction:
            return self._checked_direction(direction)
        rooms = match(_words(self.raw.get("object")), self.world.rooms, self.world)
        if rooms and not any(self._typed_room(room) for room in rooms):
            return self._which_way()
        adjacent = [r for r in rooms if r in self.room.exits.values()]
        if len(adjacent) > 1:
            return self._which(adjacent, "object")
        if adjacent or len(rooms) == 1:
            return Action("move", {"room": (adjacent or rooms)[0]})
        if not words:
            return self._which_way()
        return Action("move", {"direction": " ".join(words)})

    def _take(self):
        return self._item_action("take", self.state.room_items[self.room.id])

    def _drop(self):
        return self._item_action("drop", self.state.inventory)

    def _use(self):
        target = self._target()
        if isinstance(target, Ambiguous):
            return target
        if set(tokens(self.raw.get("object"))) & DOOR_WORDS and "object" not in self.pins:
            return self._unlock_without_naming_a_key()
        item = self._thing("object", self.state.inventory)
        if isinstance(item, Ambiguous):
            return item
        return Action("use", {"item": item} if target is None else {"item": item, "target": target})

    def _talk(self):
        return Action("talk", {"npc": self._npc(), "message": self.text})

    def _trade(self):
        mode = self.pins.get("mode", self.raw.get("mode"))
        if mode not in ("buy", "sell"):
            return Ambiguous("Do you want to buy or sell?", "mode", ("buy", "sell"))
        reach = self.state.stock if mode == "buy" else self.state.inventory
        item = self._thing("object", reach)
        if isinstance(item, Ambiguous):
            return item
        return Action("trade", {"npc": self.world.shopkeeper.id, "item": item, "mode": mode})

    def _look(self):
        if not _words(self.raw.get("object")) or not self._grounded("object"):
            return Action("look", {})
        if set(tokens(self.raw.get("object"))) <= {"around", "room", "here", "surroundings"}:
            return Action("look", {})
        keeper_here = self.room.id == self.world.shopkeeper.room
        reach = [*self.state.room_items[self.room.id], *self.state.inventory, *self.room.features, self.room.id]
        if keeper_here:
            reach += [self.world.shopkeeper.id, *self.state.stock]
        target = self._thing("object", reach)
        if isinstance(target, Ambiguous):
            return target
        return Action("look", {"target": target})

    # --- shared helpers ------------------------------------------------

    def _checked_direction(self, direction):
        """Accept a direction only if the player's words lead to it."""
        typed = tokens(self.text)
        if direction in {DIRECTION_ALIASES.get(w, MOVEMENT_VERBS.get(w, w)) for w in typed}:
            return Action("move", {"direction": direction})
        target = self.room.exits.get(direction)
        if target and self._typed_room(target):
            return Action("move", {"room": target})  # the player named the place, not the way
        return self._which_way()

    def _typed_room(self, room_id) -> bool:
        return bool(set(_words(self.world.rooms[room_id].name)) & set(self.said))

    def _which_way(self):
        return Ambiguous("Which way do you want to go?", "object", tuple(d for d in self.room.exits))

    def _item_action(self, kind, reach):
        item = self._thing("object", reach)
        return item if isinstance(item, Ambiguous) else Action(kind, {"item": item})

    def _grounded(self, slot) -> list[str]:
        """The words of the model's mention that the player really typed.

        This drops detail the model added, such as 'oil lamp' when the player said 'lamp'.
        """
        return [w for w in _words(self.raw.get(slot)) if w in self.said]

    def _thing(self, slot, reach):
        if slot in self.pins:
            return self.pins[slot]
        mention = self._grounded(slot)
        if not mention or set(mention) <= PRONOUNS:
            return self._referent(slot, reach)
        in_reach = match(mention, reach, self.world)
        if len(in_reach) == 1:
            return in_reach[0]
        if in_reach:
            return self._which(in_reach, slot)
        # Not in reach: hand the engine a real ID so it can say why it is rejected.
        everything = [*self.world.items, self.world.shopkeeper.id, *self.world.rooms]
        everything += [f for room in self.world.rooms.values() for f in room.features]
        elsewhere = match(mention, everything, self.world)
        return elsewhere[0] if elsewhere else " ".join(w for w in tokens(self.raw.get(slot)) if w not in FILLER)

    def _referent(self, slot, reach):
        used_pronoun = bool(set(tokens(self.text)) & PRONOUNS)
        if used_pronoun and len(self.referents) == 1:
            return self.referents[0]
        if used_pronoun and self.referents:
            return self._which(self.referents, slot)
        # Keep what is in reach as possible answers, so a bare name resumes the command.
        return Ambiguous("What exactly do you mean? Name the thing.", slot, tuple(reach))

    def _which(self, candidates, slot):
        names = [f"the {display_name(self.world, c)}" for c in candidates]
        listed = f"{', '.join(names[:-1])} or {names[-1]}" if len(names) > 1 else names[0]
        return Ambiguous(f"Which do you mean: {listed}?", slot, tuple(candidates))

    def _target(self):
        if "target" in self.pins:
            return self.pins["target"]
        words = tokens(self.raw.get("target"))
        if not words or not self._grounded("target"):
            return None
        if set(words) & DOOR_WORDS:
            return DOOR_TARGET
        directions = [DIRECTION_ALIASES.get(w, w) for w in words]
        if len(words) == 1 and directions[0] in DIRECTIONS:
            return directions[0]
        reach = [*self.room.features, *self.state.room_items[self.room.id], *self.state.inventory]
        return self._thing("target", reach)

    def _unlock_without_naming_a_key(self):
        keys = [i for i in self.state.inventory if self.world.is_key(i)]
        if len(keys) == 1:
            return Action("use", {"item": keys[0], "target": DOOR_TARGET})
        if keys:
            return self._which(keys, "object")
        return Action("use", {"item": "key", "target": DOOR_TARGET})

    def _npc(self):
        mention = self._grounded("object")
        keeper = self.world.shopkeeper.id
        if set(mention) <= VAGUE_NPC or match(mention, [keeper], self.world):
            return keeper
        return " ".join(mention)

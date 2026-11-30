"""The rule engine. The only code that changes game state.

`apply` is pure: it never mutates its input, does no I/O and never calls a model.
"""

import copy
from dataclasses import asdict, dataclass, field

from .world import World

# Words that mean "the locked way here" when a key is used.
DOOR_TARGET = "door"


@dataclass(frozen=True)
class Action:
    type: str
    args: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Event:
    """What happened when one action was applied. The narrator sees only these."""

    action: Action
    ok: bool
    reason: str | None = None
    data: dict = field(default_factory=dict)


@dataclass
class GameState:
    room: str
    inventory: list
    health: int
    coins: int
    flags: dict
    status: str
    room_items: dict  # room id -> item ids lying there
    stock: list  # item ids the shopkeeper holds
    unlocked: list  # "room:direction"
    consumed: list

    def public(self) -> dict:
        """The state shape required by the API contract."""
        return {
            "room": self.room,
            "inventory": list(self.inventory),
            "health": self.health,
            "coins": self.coins,
            "flags": dict(self.flags),
            "status": self.status,
        }

    def to_dict(self) -> dict:
        return asdict(self)


def new_state(world: World) -> GameState:
    start = world.start
    return GameState(
        room=start["room"],
        inventory=list(start.get("inventory") or []),
        health=start["health"],
        coins=start["coins"],
        flags={},
        status="playing",
        room_items={room.id: list(room.items) for room in world.rooms.values()},
        stock=list(world.shopkeeper.stock),
        unlocked=[],
        consumed=[],
    )


class _Rejected(Exception):
    def __init__(self, reason: str, **data):
        super().__init__(reason)
        self.reason = reason
        self.data = data


def apply(state: GameState, action: Action, world: World) -> tuple[GameState, Event]:
    """Return the new state and an event. A rejected action returns the old state."""
    handler = _HANDLERS.get(action.type)
    if state.status != "playing":
        return state, Event(action, False, "game_over")
    if handler is None:
        return state, Event(action, False, "unknown_action")
    draft = copy.deepcopy(state)
    try:
        data = handler(draft, action.args, world)
    except _Rejected as rejection:
        return state, Event(action, False, rejection.reason, rejection.data)
    _check_end(draft, world)
    return draft, Event(action, True, None, data)


def is_locked(state: GameState, world: World, room_id: str, direction: str) -> bool:
    return direction in world.rooms[room_id].locked and f"{room_id}:{direction}" not in state.unlocked


def _check_end(state: GameState, world: World) -> None:
    if state.health <= 0:
        state.status = "lost"
    elif state.room == world.win_room and state.flags.get(world.win_flag):
        state.status = "won"


def _change_health(state: GameState, world: World, delta: int) -> int:
    before = state.health
    state.health = max(0, min(world.max_health, before + delta))
    return state.health - before


def _known_item(world: World, item_id) -> str:
    if not isinstance(item_id, str) or item_id not in world.items:
        raise _Rejected("unknown_item", item=item_id)
    return item_id


def _held_item(state: GameState, world: World, item_id) -> str:
    item_id = _known_item(world, item_id)
    if item_id not in state.inventory:
        raise _Rejected("not_held", item=item_id)
    return item_id


def _check_room_for_one_more(state: GameState, world: World, item_id: str) -> None:
    if len(state.inventory) >= world.max_inventory:
        raise _Rejected("inventory_full", item=item_id)


def _move(state, args, world):
    room = world.rooms[state.room]
    direction = args.get("direction")
    if direction is None:
        wanted = args.get("room")
        direction = next((d for d, target in room.exits.items() if target == wanted), None)
    if direction not in room.exits:
        raise _Rejected("no_exit")
    if is_locked(state, world, room.id, direction):
        raise _Rejected("locked", direction=direction)
    state.room = room.exits[direction]
    entered = world.rooms[state.room]
    data = {"from": room.id, "to": entered.id, "direction": direction}
    if entered.on_enter:
        data["health_change"] = _change_health(state, world, entered.on_enter.get("health", 0))
        data["hazard"] = entered.on_enter.get("message", "")
    return data


def _take(state, args, world):
    item_id = _known_item(world, args.get("item"))
    if item_id in state.inventory:
        raise _Rejected("already_held", item=item_id)
    if item_id not in state.room_items[state.room]:
        raise _Rejected("not_here", item=item_id)
    if not world.items[item_id].portable:
        raise _Rejected("not_portable", item=item_id)
    _check_room_for_one_more(state, world, item_id)
    state.room_items[state.room].remove(item_id)
    state.inventory.append(item_id)
    return {"item": item_id}


def _drop(state, args, world):
    item_id = _held_item(state, world, args.get("item"))
    state.inventory.remove(item_id)
    state.room_items[state.room].append(item_id)
    return {"item": item_id}


def _use(state, args, world):
    item_id = _held_item(state, world, args.get("item"))
    target = args.get("target")
    if world.is_key(item_id):
        return _unlock(state, world, item_id, target)

    effect = world.items[item_id].use
    if not effect:
        raise _Rejected("no_effect", item=item_id)
    wrong_room = effect.get("room") not in (None, state.room)
    wrong_target = target is not None and target != effect.get("target")
    missing = [needed for needed in effect.get("requires", []) if needed not in state.inventory]
    if wrong_room or wrong_target or missing:
        raise _Rejected("no_effect", item=item_id)

    data = {"item": item_id, "message": effect.get("message", "")}
    for used_up in effect.get("consume", []):
        if used_up in state.inventory:
            state.inventory.remove(used_up)
            state.consumed.append(used_up)
    if "health" in effect:
        data["health_change"] = _change_health(state, world, effect["health"])
    if "set_flag" in effect:
        state.flags[effect["set_flag"]] = True
        data["flag"] = effect["set_flag"]
    return data


def _unlock(state, world, key_id, target):
    room = world.rooms[state.room]
    for direction, needed in room.locked.items():
        matches_target = target in (None, DOOR_TARGET, direction, room.exits[direction])
        if needed == key_id and matches_target and is_locked(state, world, room.id, direction):
            state.unlocked.append(f"{room.id}:{direction}")
            return {"item": key_id, "unlocked": direction}
    raise _Rejected("no_effect", item=key_id)


def _require_npc(state, world, npc):
    keeper = world.shopkeeper
    if npc != keeper.id or state.room != keeper.room:
        raise _Rejected("npc_not_here", npc=npc)


def _talk(state, args, world):
    _require_npc(state, world, args.get("npc"))
    return {"npc": args["npc"]}


def _trade(state, args, world):
    _require_npc(state, world, args.get("npc"))
    mode = args.get("mode")
    if mode == "buy":
        item_id = _known_item(world, args.get("item"))
        if item_id not in state.stock:
            raise _Rejected("not_in_stock", item=item_id)
        price = world.price(item_id)
        if price > state.coins:
            raise _Rejected("insufficient_coins", item=item_id, price=price)
        _check_room_for_one_more(state, world, item_id)
        state.coins -= price
        state.stock.remove(item_id)
        state.inventory.append(item_id)
    elif mode == "sell":
        item_id = _held_item(state, world, args.get("item"))
        price = world.sell_price(item_id)
        state.coins += price
        state.inventory.remove(item_id)
        state.stock.append(item_id)
    else:
        raise _Rejected("no_effect")
    return {"item": item_id, "mode": mode, "price": price}


def _look(state, args, world):
    target = args.get("target")
    room = world.rooms[state.room]
    if target is None or target == room.id:
        return {"target": None}
    visible = set(state.room_items[room.id]) | set(state.inventory) | set(room.features) | set(room.exits)
    if state.room == world.shopkeeper.room:
        visible |= {world.shopkeeper.id, *state.stock}
    if target not in visible:
        known = {*world.items, *world.rooms, world.shopkeeper.id}
        known.update(feature for other in world.rooms.values() for feature in other.features)
        raise _Rejected("not_here" if target in known else "unknown_item", item=target)
    return {"target": target}


def _inventory(state, args, world):
    return {}


_HANDLERS = {
    "move": _move,
    "take": _take,
    "drop": _drop,
    "use": _use,
    "talk": _talk,
    "trade": _trade,
    "look": _look,
    "inventory": _inventory,
}

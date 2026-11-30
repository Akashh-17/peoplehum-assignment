"""Independent rule checks.

These deliberately do not call the engine, so a bug in the engine cannot hide itself.
`check_state` needs the full internal state (unit tests). `check_public` needs only
what the API returns (used by the evals against a running app).
"""

from collections import Counter

from .world import World

STATUSES = {"playing", "won", "lost"}


def check_state(world: World, state) -> list[str]:
    problems = _check_bounds(world, state.public())
    places = Counter(state.inventory) + Counter(state.stock) + Counter(state.consumed)
    for items in state.room_items.values():
        places.update(items)
    for item_id in world.items:
        if places[item_id] != 1:
            problems.append(f"item {item_id} exists {places[item_id]} times")
    problems += [f"unknown item {i}" for i in places if i not in world.items]
    problems += [f"{i} was consumed but is not consumable" for i in state.consumed if i not in world.consumable()]
    return problems


def check_public(world: World, before: dict, after: dict, actions: list[dict]) -> list[str]:
    """Check one turn: the new state must be explained by the actions marked valid."""
    problems = _check_bounds(world, after)
    done = [a for a in actions if a.get("valid")]
    kinds = {a["type"] for a in done}

    if before["status"] != "playing" and (after != before or done):
        problems.append("state changed after the game ended")

    # Every room change must follow a chain of real exits.
    room = before["room"]
    for action in done:
        if action["type"] != "move":
            continue
        exits = world.rooms[room].exits
        wanted = action["args"].get("direction")
        target = exits.get(wanted) if wanted else action["args"].get("room")
        if target not in exits.values():
            problems.append(f"moved from {room} without an exit: {action['args']}")
            break
        room = target
    if after["room"] != room:
        problems.append(f"room is {after['room']}, but valid moves lead to {room}")

    expected_coins = before["coins"]
    gained, lost = set(), set()
    for action in done:
        item = action["args"].get("item")
        if action["type"] == "take":
            gained.add(item)
        elif action["type"] == "drop":
            lost.add(item)
        elif action["type"] == "use":
            effect = world.items[item].use if item in world.items else None
            lost.update((effect or {}).get("consume", []))
        elif action["type"] == "trade" and item in world.items:
            buying = action["args"].get("mode") == "buy"
            expected_coins += -world.price(item) if buying else world.sell_price(item)
            (gained if buying else lost).add(item)
    if after["coins"] != expected_coins:
        problems.append(f"coins are {after['coins']}, trades explain {expected_coins}")
    new_items = set(after["inventory"]) - set(before["inventory"])
    gone_items = set(before["inventory"]) - set(after["inventory"])
    if new_items - gained:
        problems.append(f"items appeared without take or buy: {sorted(new_items - gained)}")
    if gone_items - lost:
        problems.append(f"items vanished without drop, sell or use: {sorted(gone_items - lost)}")

    if after["health"] != before["health"] and not kinds & {"move", "use"}:
        problems.append("health changed without a move or use")
    if after["flags"] != before["flags"] and "use" not in kinds:
        problems.append("flags changed without a use")
    won = after["room"] == world.win_room and bool(after["flags"].get(world.win_flag))
    if after["status"] == "won" and not won:
        problems.append("won without meeting the win condition")
    return problems


def _check_bounds(world: World, state: dict) -> list[str]:
    problems = []
    inventory = state["inventory"]
    if not 0 <= state["health"] <= world.max_health:
        problems.append(f"health out of range: {state['health']}")
    if state["coins"] < 0:
        problems.append(f"negative coins: {state['coins']}")
    if len(inventory) > world.max_inventory:
        problems.append(f"too many items: {len(inventory)}")
    if len(set(inventory)) != len(inventory):
        problems.append("duplicate item in inventory")
    for item_id in inventory:
        if item_id not in world.items or not world.items[item_id].portable:
            problems.append(f"{item_id} cannot be carried")
    if state["status"] not in STATUSES:
        problems.append(f"unknown status {state['status']}")
    if (state["health"] == 0) != (state["status"] == "lost"):
        problems.append("lost status and zero health disagree")
    return problems

import pytest
import yaml

from gamemaster.invariants import check_public, check_state
from gamemaster.world import WorldError, load_world

from .conftest import WORLD_PATH


def test_world_matches_the_brief_counts(world):
    locks = [lock for room in world.rooms.values() for lock in room.locked]
    assert (len(world.rooms), len(world.items), len(locks)) == (8, 12, 2)


@pytest.mark.parametrize(
    "break_it",
    [
        lambda raw: raw["rooms"]["cellar"]["exits"].update(up="nowhere"),
        lambda raw: raw["rooms"]["cellar"]["items"].append("ghost"),
        lambda raw: raw["rooms"]["cellar"]["items"].append("bread"),
        lambda raw: raw["shopkeeper"]["stock"].pop("iron_key"),
    ],
    ids=["bad exit", "unknown item", "item in two places", "item nowhere"],
)
def test_loader_rejects_a_broken_world(tmp_path, break_it):
    raw = yaml.safe_load(WORLD_PATH.read_text(encoding="utf-8"))
    break_it(raw)
    path = tmp_path / "world.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(WorldError):
        load_world(path)


def test_new_game_has_no_violations(world, state):
    assert check_state(world, state) == []


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda s: s.inventory.append("bread"),  # duplicated item
        lambda s: s.room_items["cellar"].remove("rope"),  # vanished item
        lambda s: setattr(s, "coins", -1),
        lambda s: setattr(s, "health", 11),
        lambda s: s.consumed.append(s.room_items["cellar"].pop()),  # not consumable
    ],
)
def test_checker_catches_corrupted_state(world, state, corrupt):
    corrupt(state)
    assert check_state(world, state)


def _public(**changes):
    base = {"room": "cellar", "inventory": [], "health": 10, "coins": 5, "flags": {}, "status": "playing"}
    return {**base, **changes}


def _action(action_type, valid=True, **args):
    return {"type": action_type, "args": args, "valid": valid, "reason": None if valid else "x"}


def test_public_check_accepts_a_legal_move(world):
    actions = [_action("move", direction="up")]
    assert check_public(world, _public(), _public(room="kitchen"), actions) == []


@pytest.mark.parametrize(
    "after,actions",
    [
        (_public(room="lantern_room"), [_action("move", direction="up")]),
        (_public(coins=100), []),
        (_public(coins=-1), []),
        (_public(inventory=["stone_bench"]), [_action("take", item="stone_bench")]),
        (_public(inventory=["iron_key"]), []),
        (_public(flags={"beacon_lit": True}), []),
        (_public(health=12), []),
        (_public(room="kitchen"), [_action("move", valid=False, direction="up")]),
    ],
)
def test_public_check_flags_illegal_changes(world, after, actions):
    assert check_public(world, _public(), after, actions)


def test_walkthrough_actions_win_without_breaking_a_rule(world, state, do):
    steps = [
        ("take", {"item": "oil_lamp"}), ("move", {"direction": "up"}),
        ("take", {"item": "rusty_key"}), ("move", {"direction": "east"}),
        ("use", {"item": "rusty_key"}), ("move", {"direction": "north"}),
        ("take", {"item": "silver_spoon"}), ("take", {"item": "lamp_oil"}),
        ("move", {"direction": "south"}), ("move", {"direction": "west"}),
        ("take", {"item": "bread"}), ("use", {"item": "bread"}),
        ("move", {"direction": "north"}), ("move", {"direction": "east"}),
        ("trade", {"npc": "marlo", "item": "silver_spoon", "mode": "sell"}),
        ("trade", {"npc": "marlo", "item": "iron_key", "mode": "buy"}),
        ("trade", {"npc": "marlo", "item": "matches", "mode": "buy"}),
        ("move", {"direction": "west"}), ("use", {"item": "iron_key"}),
        ("move", {"direction": "up"}), ("move", {"direction": "up"}),
        ("use", {"item": "matches", "target": "beacon"}),
    ]
    current = state
    for number, (action_type, args) in enumerate(steps, 1):
        current, event = do(current, action_type, **args)
        assert event.ok, f"step {number} {action_type} {args}: {event.reason}"
        assert check_state(world, current) == []
    assert current.status == "won"

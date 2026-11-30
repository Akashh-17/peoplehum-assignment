from pathlib import Path

import pytest

from gamemaster.engine import Action, apply, new_state
from gamemaster.world import load_world

WORLD_PATH = Path(__file__).resolve().parents[1] / "world.yaml"


@pytest.fixture(scope="session")
def world():
    return load_world(WORLD_PATH)


@pytest.fixture
def state(world):
    return new_state(world)


@pytest.fixture
def at(world):
    """Build a state in a given room, moving carried items out of wherever they were."""

    def build(room, holding=(), coins=None, health=None, unlocked=()):
        built = new_state(world)
        built.room = room
        for item in holding:
            for items in built.room_items.values():
                if item in items:
                    items.remove(item)
            if item in built.stock:
                built.stock.remove(item)
            built.inventory.append(item)
        if coins is not None:
            built.coins = coins
        if health is not None:
            built.health = health
        built.unlocked.extend(unlocked)
        return built

    return build


@pytest.fixture
def do(world):
    """Apply one action and return (new_state, event)."""

    def run(current, action_type, **args):
        return apply(current, Action(action_type, args), world)

    return run

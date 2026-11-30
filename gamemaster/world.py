"""Load world.yaml and check that it is consistent before the game starts."""

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import yaml


class WorldError(ValueError):
    pass


@dataclass(frozen=True)
class Room:
    id: str
    name: str
    description: str
    exits: dict  # direction -> room id
    locked: dict  # direction -> key item id
    items: tuple
    features: dict  # scenery id -> {name, description}
    on_enter: dict | None = None  # {health, message}


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    portable: bool
    value: int
    description: str
    use: dict | None = None


@dataclass(frozen=True)
class Shopkeeper:
    id: str
    name: str
    room: str
    personality: str
    stock: dict  # item id -> price


@dataclass(frozen=True)
class World:
    title: str
    intro: str
    examples: tuple
    rooms: dict
    items: dict
    shopkeeper: Shopkeeper
    start: dict
    win_room: str
    win_flag: str
    win_message: str
    lose_message: str
    max_health: int = 10
    max_inventory: int = 5
    flags: tuple = field(default=())

    def price(self, item_id: str) -> int:
        """Listed price: the opening stock price, otherwise the item's value."""
        return self.shopkeeper.stock.get(item_id, self.items[item_id].value)

    def sell_price(self, item_id: str) -> int:
        return self.price(item_id) // 2

    def is_key(self, item_id: str) -> bool:
        return any(item_id in room.locked.values() for room in self.rooms.values())

    def consumable(self) -> set:
        return {c for item in self.items.values() if item.use for c in item.use.get("consume", [])}


def load_world(path: str | Path) -> World:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        world = _build(raw)
    except (OSError, yaml.YAMLError, KeyError, TypeError, AttributeError) as error:
        raise WorldError(f"cannot load world from {path}: {error!r}") from error
    _validate(world, raw)
    return world


def _build(raw: dict) -> World:
    rooms = {
        room_id: Room(
            id=room_id,
            name=data["name"],
            description=data.get("description", ""),
            exits=dict(data.get("exits") or {}),
            locked=dict(data.get("locked") or {}),
            items=tuple(data.get("items") or []),
            features=dict(data.get("features") or {}),
            on_enter=data.get("on_enter"),
        )
        for room_id, data in raw["rooms"].items()
    }
    items = {
        item_id: Item(
            id=item_id,
            name=data["name"],
            portable=bool(data["portable"]),
            value=int(data.get("value", 0)),
            description=data.get("description", ""),
            use=data.get("use"),
        )
        for item_id, data in raw["items"].items()
    }
    keeper = raw["shopkeeper"]
    rules = raw.get("rules") or {}
    flag = raw["win"]["requires"]["flag"]
    return World(
        title=raw.get("title", "Text Adventure"),
        intro=" ".join(raw.get("intro", "").split()),
        examples=tuple(raw.get("examples") or ["look around"]),
        rooms=rooms,
        items=items,
        shopkeeper=Shopkeeper(
            id=keeper["id"],
            name=keeper.get("name", keeper["id"].title()),
            room=keeper["room"],
            personality=keeper.get("personality", ""),
            stock=dict(keeper.get("stock") or {}),
        ),
        start=raw["start"],
        win_room=raw["win"]["room"],
        win_flag=flag,
        win_message=raw["win"].get("message", "You have won!"),
        lose_message=(raw.get("lose") or {}).get("message", "You have lost."),
        max_health=int(rules.get("max_health", 10)),
        max_inventory=int(rules.get("max_inventory", 5)),
    )


def _validate(world: World, raw: dict) -> None:
    problems = []
    for room in world.rooms.values():
        problems += [f"{room.id}: exit to unknown room {t}" for t in room.exits.values() if t not in world.rooms]
        for direction, key in room.locked.items():
            if direction not in room.exits or key not in world.items:
                problems.append(f"{room.id}: bad lock {direction}: {key}")
    for room_id in (world.start["room"], world.win_room, world.shopkeeper.room):
        if room_id not in world.rooms:
            problems.append(f"unknown room {room_id}")

    placed = Counter(world.start.get("inventory") or [])
    placed.update(list(world.shopkeeper.stock))  # a dict would add its prices as counts
    for room in world.rooms.values():
        placed.update(room.items)
    problems += [f"unknown item {i}" for i in placed if i not in world.items]
    problems += [f"item {i} placed {placed[i]} times" for i in world.items if placed[i] != 1]
    if problems:
        raise WorldError("; ".join(problems))

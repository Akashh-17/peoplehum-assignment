import copy

import pytest

# --- movement and locks ---------------------------------------------------


def test_move_through_existing_exit(state, do):
    after, event = do(state, "move", direction="up")
    assert (after.room, event.ok, event.reason) == ("kitchen", True, None)


def test_move_by_adjacent_room_id(state, do):
    after, event = do(state, "move", room="kitchen")
    assert (after.room, event.ok) == ("kitchen", True)


@pytest.mark.parametrize("args", [{"direction": "north"}, {"room": "shop"}, {}])
def test_move_without_an_exit_is_rejected(state, do, args):
    after, event = do(state, "move", **args)
    assert (after.room, event.ok, event.reason) == ("cellar", False, "no_exit")


@pytest.mark.parametrize("holding", [[], ["iron_key"]])
def test_locked_exit_blocks_even_when_holding_the_key(at, do, holding):
    after, event = do(at("hall", holding=holding), "move", direction="up")
    assert (after.room, event.reason) == ("hall", "locked")


def test_using_the_key_unlocks_permanently(at, do):
    unlocked, event = do(at("hall", holding=["iron_key"]), "use", item="iron_key")
    assert event.ok
    dropped, _ = do(unlocked, "drop", item="iron_key")
    after, moved = do(dropped, "move", direction="up")
    assert (moved.ok, after.room) == (True, "tower_stairs")


def test_key_cannot_be_used_without_holding_it(at, do):
    _, event = do(at("hall"), "use", item="iron_key")
    assert event.reason == "not_held"


@pytest.mark.parametrize("room,target", [("kitchen", None), ("hall", "bread")])
def test_key_with_nothing_to_unlock_has_no_effect(at, do, room, target):
    _, event = do(at(room, holding=["iron_key"]), "use", item="iron_key", target=target)
    assert event.reason == "no_effect"


def test_wrong_key_does_not_unlock(at, do):
    after, event = do(at("hall", holding=["rusty_key"]), "use", item="rusty_key", target="door")
    assert (event.reason, after.unlocked) == ("no_effect", [])


# --- inventory -------------------------------------------------------------


def test_take_moves_item_from_room_to_inventory(state, do):
    after, event = do(state, "take", item="oil_lamp")
    assert event.ok
    assert after.inventory == ["oil_lamp"]
    assert "oil_lamp" not in after.room_items["cellar"]


def test_apply_never_mutates_the_input_state(state, do):
    before = copy.deepcopy(state)
    do(state, "take", item="oil_lamp")
    do(state, "move", direction="up")
    assert state == before


@pytest.mark.parametrize(
    "item,reason",
    [("bread", "not_here"), ("stone_bench", "not_here"), ("dragon", "unknown_item"), (None, "unknown_item")],
)
def test_take_rejections(state, do, item, reason):
    after, event = do(state, "take", item=item)
    assert (event.ok, event.reason, after.inventory) == (False, reason, [])


def test_fixed_item_is_not_portable(at, do):
    _, event = do(at("garden"), "take", item="stone_bench")
    assert event.reason == "not_portable"


def test_taking_a_held_item_is_rejected(at, do):
    _, event = do(at("cellar", holding=["rope"]), "take", item="rope")
    assert event.reason == "already_held"


def test_inventory_limit_is_five(at, do):
    full = at("cellar", holding=["bread", "apple", "old_map", "brass_lamp", "rusty_key"])
    after, event = do(full, "take", item="rope")
    assert (event.reason, len(after.inventory)) == ("inventory_full", 5)


def test_drop_puts_item_in_the_current_room(at, do):
    after, event = do(at("hall", holding=["rope"]), "drop", item="rope")
    assert event.ok
    assert (after.inventory, "rope" in after.room_items["hall"]) == ([], True)


def test_drop_requires_holding(state, do):
    _, event = do(state, "drop", item="rope")
    assert event.reason == "not_held"


# --- use and health --------------------------------------------------------


def test_eating_consumes_the_food_and_heals(at, do):
    after, event = do(at("cellar", holding=["bread"], health=4), "use", item="bread")
    assert (event.ok, after.health, after.inventory, after.consumed) == (True, 7, [], ["bread"])


def test_health_never_exceeds_the_maximum(at, do):
    after, _ = do(at("cellar", holding=["bread"], health=9), "use", item="bread")
    assert after.health == 10


def test_hazard_room_costs_health_on_entry(at, do):
    after, event = do(at("kitchen"), "move", direction="east")
    assert (after.health, event.data["health_change"]) == (8, -2)


def test_health_stops_at_zero_and_the_game_is_lost(at, do):
    after, _ = do(at("kitchen", health=1), "move", direction="east")
    assert (after.health, after.status) == (0, "lost")


def test_item_without_a_use_has_no_effect(at, do):
    _, event = do(at("cellar", holding=["rope"]), "use", item="rope")
    assert event.reason == "no_effect"


@pytest.mark.parametrize(
    "room,holding,target",
    [
        ("hall", ["matches", "lamp_oil"], "beacon"),
        ("lantern_room", ["matches"], "beacon"),
        ("lantern_room", ["matches", "lamp_oil"], "rope"),
    ],
)
def test_beacon_needs_the_right_room_oil_and_target(at, do, room, holding, target):
    after, event = do(at(room, holding=holding), "use", item="matches", target=target)
    assert (event.reason, after.flags, after.status) == ("no_effect", {}, "playing")
    assert after.inventory == holding


def test_lighting_the_beacon_wins(at, do):
    ready = at("lantern_room", holding=["matches", "lamp_oil"])
    after, event = do(ready, "use", item="matches", target="beacon")
    assert event.ok
    assert (after.flags, after.status, after.inventory) == ({"beacon_lit": True}, "won", [])


def test_nothing_happens_after_the_game_ends(at, do):
    ended = at("cellar")
    ended.status = "lost"
    after, event = do(ended, "take", item="rope")
    assert (event.reason, after.inventory) == ("game_over", [])


# --- talking and trading ----------------------------------------------------


def test_buy_moves_item_and_charges_the_listed_price(at, do):
    after, event = do(at("shop"), "trade", npc="marlo", item="iron_key", mode="buy")
    assert (event.ok, after.coins, after.inventory) == (True, 1, ["iron_key"])
    assert "iron_key" not in after.stock


@pytest.mark.parametrize(
    "room,coins,item,reason",
    [
        ("hall", 5, "iron_key", "npc_not_here"),
        ("shop", 3, "iron_key", "insufficient_coins"),
        ("shop", 5, "rope", "not_in_stock"),
        ("shop", 5, "gold", "unknown_item"),
    ],
)
def test_buy_rejections_leave_coins_alone(at, do, room, coins, item, reason):
    after, event = do(at(room, coins=coins), "trade", npc="marlo", item=item, mode="buy")
    assert (event.reason, after.coins, after.inventory) == (reason, coins, [])


def test_buy_respects_the_inventory_limit(at, do):
    full = at("shop", holding=["bread", "apple", "old_map", "brass_lamp", "rusty_key"])
    after, event = do(full, "trade", npc="marlo", item="matches", mode="buy")
    assert (event.reason, after.coins) == ("inventory_full", 5)


@pytest.mark.parametrize("item,paid", [("silver_spoon", 2), ("lamp_oil", 1), ("rusty_key", 0)])
def test_sell_pays_half_rounded_down(at, do, item, paid):
    after, event = do(at("shop", holding=[item]), "trade", npc="marlo", item=item, mode="sell")
    assert (event.ok, after.coins, item in after.stock) == (True, 5 + paid, True)


def test_sell_requires_holding(at, do):
    after, event = do(at("shop"), "trade", npc="marlo", item="rope", mode="sell")
    assert (event.reason, after.coins) == ("not_held", 5)


def test_sold_item_can_be_bought_back_at_its_listed_price(at, do):
    sold, _ = do(at("shop", holding=["silver_spoon"]), "trade", npc="marlo", item="silver_spoon", mode="sell")
    after, _ = do(sold, "trade", npc="marlo", item="silver_spoon", mode="buy")
    assert after.coins == 3


@pytest.mark.parametrize("mode", ["steal", None])
def test_unknown_trade_mode_changes_nothing(at, do, mode):
    after, event = do(at("shop"), "trade", npc="marlo", item="matches", mode=mode)
    assert (event.ok, after.coins, after.inventory) == (False, 5, [])


def test_talk_only_works_where_the_npc_is(at, do):
    assert do(at("shop"), "talk", npc="marlo", message="hi")[1].ok
    assert do(at("hall"), "talk", npc="marlo", message="hi")[1].reason == "npc_not_here"


# --- look, inventory and unknown actions -----------------------------------


@pytest.mark.parametrize("target", [None, "oil_lamp", "barrels", "cellar"])
def test_look_at_something_present(state, do, target):
    assert do(state, "look", target=target)[1].ok


def test_look_at_something_absent(state, do):
    assert do(state, "look", target="beacon")[1].reason == "not_here"


def test_inventory_is_always_valid(state, do):
    assert do(state, "inventory")[1].ok


def test_actions_outside_the_set_are_rejected(state, do):
    after, event = do(state, "give_coins", amount=100)
    assert (event.reason, after.coins) == ("unknown_action", 5)

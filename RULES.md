# Game rules

No starter kit was provided with the brief. These rules are the brief's "rules in short" table, plus the details this world needs. `world.yaml` holds every value; `gamemaster/engine.py` enforces every rule.

| Area | Rule |
|---|---|
| Movement | Move only through an exit of the current room. |
| Locks | A locked exit blocks movement, even while you hold its key. `use` the key there, holding it, to unlock that exit permanently. |
| Inventory | At most 5 items. Only portable items can be taken. You can only drop or use what you hold. |
| Conservation | Every item is in exactly one place: a room, your inventory or the shopkeeper's stock. Only bread, apple, matches and lamp oil can be consumed. |
| Health | Starts at 10 and stays between 0 and 10. At 0 the game is lost. |
| Hazards | Entering the Bramble Garden costs 2 health. Entering the Tower Stairs costs 1. |
| Food | Using bread restores 3 health and using an apple restores 2. Both are consumed. |
| Beacon | Use the matches on the beacon, in the Lantern Room, while holding the lamp oil. Both are consumed and `beacon_lit` is set. |
| Coins | Never negative. Only trades change them. |
| Buying | Only in the shop, only items in stock, at the listed price, if you can afford it and have a free slot. |
| Selling | Only in the shop, only items you hold. The shopkeeper pays half the listed price, rounded down, and adds the item to stock. |
| Listed price | The opening stock price for the iron key (4) and matches (2). Any other item uses its `value` in `world.yaml`. |
| Winning | Be in the Lantern Room with `beacon_lit` set. The game then ends. |
| After the end | No action changes anything. |

## Known soft lock

Selling an item you need and then spending the coins can leave you unable to buy it back, because the shop sells at twice what it pays. The game does not detect this. Start a new game or load a save.

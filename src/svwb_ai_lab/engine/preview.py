"""エンジンの観測を確認するための小規模な自作盤面。"""

from dataclasses import asdict
from json import dumps

from .core import GameEngine
from .model import CardDefinition, Seat
from .rules import Deck, Ruleset


def preview(seed: int, seat: Seat, start_turn: bool) -> str:
    ruleset = Ruleset(
        ruleset_id="orchard-research",
        revision="1",
        factions=frozenset({"orchard"}),
        deck_size=6,
        copy_limit=2,
        opening_hand_size=2,
        hand_limit=4,
        starting_health=12,
        resource_cap=4,
    )
    catalog = (
        CardDefinition("basket", "1", "柳のかご", "basket", None, 1, 0, 2),
        CardDefinition("picker", "1", "りんご摘み", "picker", "orchard", 2, 2, 3),
        CardDefinition("keeper", "1", "果樹園の番人", "keeper", "orchard", 3, 2, 5),
    )
    engine = GameEngine(ruleset, catalog)
    deck = Deck("orchard", ("basket", "basket", "picker", "picker", "keeper", "keeper"))
    decks = (deck, deck)
    state = (
        engine.new_game(decks, seed).state if start_turn else engine.prepare_opening(decks, seed)
    )
    observation = engine.observe(state, seat)
    data = asdict(observation)
    for candidate, action in zip(data["actions"], observation.actions, strict=True):
        candidate["action_id"] = action.action_id
    return dumps(
        {"profile": "fixture", "fixture": ruleset.ruleset_id, "observation": data},
        ensure_ascii=False,
        indent=2,
    )

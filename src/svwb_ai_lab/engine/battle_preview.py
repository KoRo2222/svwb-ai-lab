"""M1.3の個別遷移を確認する自作盤面。"""

from dataclasses import asdict, replace
from json import dumps

from .core import GameEngine
from .model import (
    Ability,
    ActionKind,
    CardDefinition,
    CardInstance,
    CardKind,
    Effect,
    EffectKind,
    EffectTarget,
    EventKind,
    Keyword,
    Phase,
    Seat,
    Target,
    Trigger,
)
from .profiles import official_profile
from .rules import Deck, Ruleset


def preview_battle(scenario: str, seed: int) -> str:
    profile = official_profile()
    settings = profile.battle_rules
    rules = Ruleset("battle-research", "1", frozenset({"workshop"}), 6, 6, 2, 9, 20, 10)
    unit = CardDefinition("smith", "1", "工房の鍛冶師", "smith", None, 2, 2, 2)
    ward = replace(unit, card_id="shield", name="工房の衛兵", keywords=frozenset({Keyword.WARD}))
    spell = CardDefinition(
        "spark",
        "1",
        "火花の試験",
        "spark",
        None,
        1,
        0,
        0,
        kind=CardKind.SPELL,
        abilities=(
            Ability(Trigger.SPELL, (Effect(EffectKind.DAMAGE, 2, EffectTarget.CHOSEN_FOLLOWER),)),
        ),
    )
    engine = GameEngine(rules, (unit, ward, spell), settings)
    deck = Deck("workshop", ("smith",) * 6)
    state = engine.prepare_opening((deck, deck), seed)
    actor: Seat = 0
    own, rival = state.players
    enemy_board = () if scenario == "leader" else (CardInstance(100, ward, 1, 1),)
    attacker = CardInstance(101, unit, 0, 0)
    if scenario == "keyword":
        attacker = replace(
            attacker, definition=replace(unit, keywords=frozenset({Keyword.RUSH})), entered_turn=7
        )
    hand = (CardInstance(102, spell if scenario == "effect" else unit, 0, 0),)
    own = replace(own, hand=hand, board=(attacker,), resource=4, resource_max=4, turns_taken=7)
    state = replace(
        state,
        players=(own, replace(rival, board=enemy_board)),
        active=actor,
        first_seat=0,
        phase=Phase.TURN,
    )
    kind = {
        "play": ActionKind.PLAY,
        "combat": ActionKind.ATTACK,
        "leader": ActionKind.ATTACK,
        "evolve": ActionKind.EVOLVE,
        "super-evolve": ActionKind.SUPER_EVOLVE,
        "keyword": ActionKind.ATTACK,
        "effect": ActionKind.PLAY,
    }[scenario]
    before = engine.observe(state, actor)
    action = next(
        candidate
        for candidate in before.actions
        if candidate.kind == kind and (scenario != "keyword" or candidate.target == Target(1, 0))
    )
    transition = engine.apply(state, action)
    labels = {
        EventKind.CARD_PLAYED: "カードを使用",
        EventKind.ATTACKED: "攻撃を宣言",
        EventKind.DAMAGE: "ダメージ",
        EventKind.HEALED: "回復",
        EventKind.DESTROYED: "破壊して墓場へ移動",
        EventKind.EVOLVED: "進化",
        EventKind.SUPER_EVOLVED: "超進化",
        EventKind.EFFECT_RESOLVED: "効果の解決",
        EventKind.FINISHED: "終局",
        EventKind.CARD_DRAWN: "ドロー",
        EventKind.DRAW_OVERFLOW: "手札上限を超えたドロー",
        EventKind.TURN_STARTED: "ターン開始",
    }
    observed_events = engine.observe_events(transition.events, actor)
    return dumps(
        {
            "profile": "component_fixture",
            "message": "自作の個別検証盤面です。正式対戦は開始していません。",
            "action": {"action_id": action.action_id, **asdict(action)},
            "before": asdict(before),
            "after": asdict(engine.observe(transition.state, actor)),
            "events": [
                {"message": labels[event.kind], **asdict(event)} for event in observed_events
            ],
        },
        ensure_ascii=False,
        indent=2,
    )

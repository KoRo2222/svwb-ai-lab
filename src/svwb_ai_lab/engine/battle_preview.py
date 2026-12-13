"""M1.3の個別遷移を確認する自作盤面。"""

from dataclasses import dataclass, replace

from .core import GameEngine
from .effects import BattleUnsupportedError
from .model import (
    Ability,
    Action,
    ActionKind,
    CardDefinition,
    CardInstance,
    CardKind,
    Effect,
    EffectKind,
    EffectTarget,
    Evolution,
    GameState,
    Keyword,
    Observation,
    ObservedEvent,
    Phase,
    Seat,
    Selection,
    Trigger,
)
from .profiles import official_profile
from .rules import Deck, Ruleset
from .zones import resolve_direct_summon

SCENARIOS: dict[str, ActionKind | None] = {
    "play": ActionKind.PLAY,
    "combat": ActionKind.ATTACK,
    "leader": ActionKind.ATTACK,
    "evolve": ActionKind.EVOLVE,
    "super-evolve": ActionKind.SUPER_EVOLVE,
    "keyword": ActionKind.ATTACK,
    "effect": ActionKind.PLAY,
    "multi-target": ActionKind.PLAY,
    "extra-choice": ActionKind.PLAY,
    "trigger-chain": ActionKind.PLAY,
    "super-combat": ActionKind.ATTACK,
    "super-ability": ActionKind.ATTACK,
    "super-lethal": ActionKind.ATTACK,
    "post-attack": ActionKind.ATTACK,
    "keyword-options": ActionKind.ATTACK,
    "simultaneous-lethal": ActionKind.ATTACK,
    "summon": ActionKind.PLAY,
    "direct-summon": None,
    "transform": ActionKind.PLAY,
    "transform-loss": ActionKind.PLAY,
    "leader-barrier": ActionKind.ATTACK,
    "clash-barrier": ActionKind.ATTACK,
    "super-barrier": ActionKind.ATTACK,
    "barrier-overlap": ActionKind.ATTACK,
}
_WAITING = {"super-lethal": "R08.90", "transform-loss": "R16.91", "barrier-overlap": "R16.90"}


@dataclass(frozen=True, slots=True)
class BattlePreview:
    scenario: str
    before: Observation
    after: Observation
    steps: tuple[Action, ...]
    choices: tuple[Observation, ...]
    events: tuple[ObservedEvent, ...]
    rule_id: str | None = None
    detail: str | None = None


def _preview_state(scenario: str, seed: int) -> tuple[GameEngine, GameState]:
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
    enemy_unit = CardInstance(100, ward, 1, 1)
    enemy_board: tuple[CardInstance, ...] = (
        () if scenario in ("leader", "post-attack", "simultaneous-lethal") else (enemy_unit,)
    )
    attacker = CardInstance(101, unit, 0, 0)
    our_board: tuple[CardInstance, ...] = (attacker,)
    hand_card = spell if scenario == "effect" else unit
    hit = Effect(EffectKind.DAMAGE, 2, EffectTarget.CHOSEN_FOLLOWER)
    destroy = Effect(EffectKind.DESTROY, 1, EffectTarget.ATTACK_OPPONENT)
    if scenario in ("multi-target", "extra-choice"):
        enemy_board = (*enemy_board, CardInstance(103, unit, 1, 1))
        if scenario == "multi-target":
            hand_card = replace(
                spell,
                name="連鎖する火花",
                abilities=(Ability(Trigger.SPELL, (hit,), target_count=2),),
            )
        else:
            effects = (Effect(EffectKind.DRAW, 1), replace(hit, selection=Selection(0, 1)))
            hand_card = replace(
                spell, name="ひらめきの試験", abilities=(Ability(Trigger.SPELL, effects),)
            )
    elif scenario == "trigger-chain":
        draw = Effect(EffectKind.DRAW, 1)
        ping = Effect(EffectKind.DAMAGE, 2, EffectTarget.RANDOM_ENEMY_FOLLOWER)
        mine = replace(unit, name="工房の警報", abilities=(Ability(Trigger.LAST_WORDS, (draw,)),))
        their = replace(
            unit, name="工房の連動装置", abilities=(Ability(Trigger.LAST_WORDS, (ping,)),)
        )
        our_board = (replace(attacker, definition=mine),)
        enemy_board = (replace(enemy_unit, definition=their),)
        hand_card = spell
    elif scenario in ("super-combat", "super-ability", "super-lethal"):
        attacker = replace(attacker, evolution=Evolution.SUPER)
        if scenario == "super-ability":
            attack_ability = Ability(Trigger.ATTACK, (destroy,))
            attacker = replace(
                attacker, definition=replace(unit, name="工房の先鋒", abilities=(attack_ability,))
            )
        else:
            clash = Ability(Trigger.CLASH, (destroy,))
            enemy = replace(
                ward,
                name="工房の斬り手",
                abilities=(clash,),
                keywords=frozenset({Keyword.WARD, Keyword.BANE}),
            )
            enemy_board = (replace(enemy_unit, definition=enemy),)
        our_board = (attacker,)
    elif scenario == "simultaneous-lethal":
        ability = Ability(
            Trigger.ATTACK, (Effect(EffectKind.DAMAGE, 1, EffectTarget.BOTH_LEADERS),)
        )
        our_board = (
            replace(
                attacker, definition=replace(unit, name="工房の危険物係", abilities=(ability,))
            ),
        )
        own = replace(own, health=1)
        rival = replace(rival, health=1)
    elif scenario in ("summon", "direct-summon", "transform", "transform-loss"):
        product = replace(
            unit,
            name="工房の人形",
            abilities=(Ability(Trigger.FANFARE, (Effect(EffectKind.DRAW, 1),)),),
        )
        if scenario == "summon":
            effect = Effect(EffectKind.SUMMON, 2, EffectTarget.OWN_BOARD, card=product)
            hand_card = replace(
                spell, name="人形の組み立て", abilities=(Ability(Trigger.SPELL, (effect,)),)
            )
            our_board = (
                *our_board,
                CardInstance(104, unit, 0, 0),
                CardInstance(105, unit, 0, 0),
                CardInstance(106, unit, 0, 0),
            )
        elif scenario == "direct-summon":
            entrant = replace(product, name="工房の待機人形", direct_summon_turn=7)
            own = replace(own, deck=(CardInstance(107, entrant, 0, 0), *own.deck))
        else:
            effect = Effect(EffectKind.TRANSFORM, 1, EffectTarget.CHOSEN_FOLLOWER, card=product)
            transformation = (effect, hit) if scenario == "transform-loss" else (effect,)
            hand_card = replace(
                spell, name="軟化の試験", abilities=(Ability(Trigger.SPELL, transformation),)
            )
            enemy_board = (replace(enemy_unit, damage=1, barrier_granted=True),)
    elif scenario in ("leader-barrier", "clash-barrier", "super-barrier", "barrier-overlap"):
        if scenario == "leader-barrier":
            rival = replace(rival, barrier=True)
            enemy_board = ()
        elif scenario == "super-barrier":
            rival = replace(rival, barrier=True, health=1)
            our_board = (replace(attacker, evolution=Evolution.SUPER),)
        elif scenario == "barrier-overlap":
            our_board = (replace(attacker, evolution=Evolution.SUPER, barrier_granted=True),)
        else:
            shield = Effect(EffectKind.GRANT_BARRIER, 1, EffectTarget.SOURCE_FOLLOWER)
            counter = Effect(EffectKind.DAMAGE, 3, EffectTarget.ATTACK_OPPONENT)
            attacking = replace(
                unit, name="工房の防盾兵", health=5, abilities=(Ability(Trigger.ATTACK, (shield,)),)
            )
            defending = replace(
                ward, name="工房の迎撃兵", health=5, abilities=(Ability(Trigger.CLASH, (counter,)),)
            )
            our_board = (replace(attacker, definition=attacking),)
            enemy_board = (replace(enemy_unit, definition=defending),)
    elif scenario in ("keyword", "keyword-options"):
        attacker = replace(
            attacker,
            definition=replace(unit, name="工房の突撃兵", keywords=frozenset({Keyword.RUSH})),
            entered_turn=7,
        )
        our_board = (attacker,)
        if scenario == "keyword-options":
            storm = replace(unit, name="工房の速攻兵", keywords=frozenset({Keyword.STORM}))
            our_board = (*our_board, CardInstance(103, storm, 0, 0, entered_turn=7))
            hidden_ward = replace(ward, keywords=frozenset({Keyword.WARD, Keyword.STEALTH}))
            enemy_board = (CardInstance(100, hidden_ward, 1, 1), CardInstance(104, unit, 1, 1))
    hand = (CardInstance(102, hand_card, 0, 0),)
    own = replace(own, hand=hand, board=our_board, resource=4, resource_max=4, turns_taken=7)
    state = replace(
        state,
        players=(
            own,
            replace(
                rival, board=enemy_board, health=1 if scenario == "super-lethal" else rival.health
            ),
        ),
        active=actor,
        first_seat=0,
        phase=Phase.TURN,
    )
    return engine, state


def run_battle_preview(scenario: str, seed: int) -> BattlePreview:
    engine, state = _preview_state(scenario, seed)
    actor: Seat = 0
    before = engine.observe(state, actor)
    if scenario == "direct-summon":
        assert engine.battle_rules is not None
        updated, summoned = resolve_direct_summon(state, actor, engine.battle_rules.field_limit)
        if not summoned:
            raise ValueError("発動窓で期待した直接召喚が発生しませんでした")
        return BattlePreview(
            scenario,
            before,
            engine.observe(updated, actor),
            (),
            (),
            engine.observe_events(summoned, actor),
        )
    action = next(
        candidate for candidate in before.actions if candidate.kind == SCENARIOS[scenario]
    )
    try:
        transition = engine.apply(state, action)
    except BattleUnsupportedError as error:
        if _WAITING.get(scenario) == error.rule_id:
            return BattlePreview(
                scenario, before, before, (action,), (), (), error.rule_id, str(error)
            )
        raise
    if scenario in _WAITING:
        raise ValueError("期待した裁定保留で停止しませんでした")
    current = engine.observe(transition.state, actor)
    choices: list[Observation] = []
    steps = [action]
    events = list(engine.observe_events(transition.events, actor))
    while current.phase == Phase.CHOICE:
        choices.append(current)
        answer = next(
            candidate
            for candidate in current.actions
            if candidate.kind == ActionKind.SELECT and candidate.targets
        )
        steps.append(answer)
        transition = engine.apply(transition.state, answer)
        current = engine.observe(transition.state, actor)
        events.extend(engine.observe_events(transition.events, actor))
    if scenario == "post-attack":
        if not any(blocked.rule_id == "R06.90" for blocked in current.blocked_actions):
            raise ValueError("期待した攻撃後の確認待ち候補が表示されませんでした")
        return BattlePreview(
            scenario,
            before,
            current,
            tuple(steps),
            tuple(choices),
            tuple(events),
            "R06.90",
            "攻撃後の進化・超進化の可否と、その後の攻撃権は確認待ちです。",
        )
    return BattlePreview(scenario, before, current, tuple(steps), tuple(choices), tuple(events))

from dataclasses import replace

import pytest

from svwb_ai_lab.engine.battle import resolve_turn_abilities
from svwb_ai_lab.engine.core import GameEngine
from svwb_ai_lab.engine.effects import BattleUnsupportedError
from svwb_ai_lab.engine.model import (
    Ability,
    Action,
    ActionKind,
    CardDefinition,
    CardInstance,
    CardKind,
    Effect,
    EffectKind,
    EffectTarget,
    EventKind,
    Evolution,
    GameState,
    Keyword,
    Phase,
    Seat,
    Target,
    Trigger,
)
from svwb_ai_lab.engine.profiles import official_profile
from svwb_ai_lab.engine.rules import Deck, Ruleset

UNIT = CardDefinition("unit", "1", "工作兵", "unit", None, 2, 2, 2)
AMULET = replace(UNIT, card_id="amulet", name="石飾り", kind=CardKind.AMULET, attack=0, health=0)
HIT = Effect(EffectKind.DAMAGE, 2, EffectTarget.CHOSEN_FOLLOWER)
HEAL = Effect(EffectKind.HEAL, 1)
DRAW = Effect(EffectKind.DRAW, 1)
SPELL = replace(
    AMULET,
    card_id="spell",
    name="雷の試験",
    kind=CardKind.SPELL,
    abilities=(Ability(Trigger.SPELL, (HIT,)),),
)
PROFILE = official_profile()
RULES = Ruleset("battle-test", "1", frozenset({"workshop"}), 6, 6, 2, 9, 20, 10)
ENGINE = GameEngine(RULES, (UNIT,), PROFILE.battle_rules)
DECK = Deck("workshop", ("unit",) * 6)


def card(number: int, seat: Seat, definition: CardDefinition = UNIT) -> CardInstance:
    return CardInstance(number, definition, seat, seat)


def fixture(
    *,
    hand: tuple[CardInstance, ...] = (),
    field: tuple[CardInstance, ...] = (),
    enemy: tuple[CardInstance, ...] = (),
    pp: int = 4,
    turn: int = 7,
    first: Seat = 0,
    health: int = 20,
    enemy_health: int = 20,
) -> GameState:
    opening = ENGINE.prepare_opening((DECK, DECK), 7)
    left, right = opening.players
    return replace(
        opening,
        active=0,
        first_seat=first,
        phase=Phase.TURN,
        players=(
            replace(
                left,
                hand=hand,
                board=field,
                resource=pp,
                resource_max=pp,
                turns_taken=turn,
                health=health,
            ),
            replace(right, board=enemy, health=enemy_health),
        ),
    )


def options(state: GameState, kind: ActionKind) -> tuple[Action, ...]:
    return tuple(action for action in ENGINE.legal_actions(state, 0) if action.kind == kind)


@pytest.mark.parametrize("definition", [UNIT, AMULET])
def test_R04_02_R05_01_play_fifth_card_and_pay(definition: CardDefinition) -> None:
    stored = card(101, 0, definition)
    field = tuple(card(200 + i, 0) for i in range(4))
    state = fixture(hand=(stored,), field=field, pp=2)
    played = ENGINE.apply(state, options(state, ActionKind.PLAY)[0]).state
    assert played.players[0].board[:4] == field
    assert played.players[0].board[-1].instance_id == stored.instance_id
    assert played.players[0].resource == 0 and not played.players[0].hand
    assert state.players[0].resource == 2 and state.players[0].hand == (stored,)
    assert played.rng_state is state.rng_state
    for invalid in (
        fixture(hand=(stored,), field=(*field, card(300, 0))),
        fixture(hand=(stored,), pp=1),
    ):
        assert not options(invalid, ActionKind.PLAY)
        with pytest.raises(ValueError, match="選べません"):
            ENGINE.apply(invalid, Action(0, invalid.decision, ActionKind.PLAY, 0))


def test_R04_05_targeted_spell_moves_to_discard_on_full_board() -> None:
    spell = card(101, 0, SPELL)
    state = fixture(
        hand=(spell,), field=tuple(card(200 + i, 0) for i in range(5)), enemy=(card(300, 1),)
    )
    transition = ENGINE.apply(state, options(state, ActionKind.PLAY)[0])
    assert transition.state.players[0].board == state.players[0].board
    assert transition.state.players[0].discard == (spell,)
    assert not transition.state.players[1].board
    assert [event.kind for event in transition.events] == [
        EventKind.CARD_PLAYED,
        EventKind.DAMAGE,
        EventKind.DESTROYED,
        EventKind.EFFECT_RESOLVED,
    ]


def test_R05_02_R09_03_no_target_spell_and_aura() -> None:
    aura = replace(UNIT, keywords=frozenset({Keyword.AURA}))
    unit = replace(UNIT, abilities=(Ability(Trigger.FANFARE, (HIT,)),))
    state = fixture(hand=(card(101, 0, SPELL), card(102, 0, unit)), enemy=(card(103, 1, aura),))
    assert options(state, ActionKind.PLAY) == (Action(0, state.decision, ActionKind.PLAY, 1),)
    after = ENGINE.apply(state, options(state, ActionKind.PLAY)[0]).state
    assert after.players[1] is state.players[1]
    with pytest.raises(ValueError, match="選べません"):
        ENGINE.apply(state, Action(0, state.decision, ActionKind.PLAY, 0, Target(1, 0)))


def test_R04_03_R06_02_mutual_damage_and_destruction() -> None:
    own, enemy = card(101, 0), card(102, 1)
    state = fixture(field=(own,), enemy=(enemy,))
    action = options(state, ActionKind.ATTACK)[0]
    transition = ENGINE.apply(state, action)
    assert all(not player.board for player in transition.state.players)
    assert [player.discard[0].instance_id for player in transition.state.players] == [101, 102]
    assert sum(event.kind == EventKind.DAMAGE for event in transition.events) == 2
    assert state.players[0].board == (own,) and state.players[1].board == (enemy,)
    survive = fixture(field=(own,), enemy=(card(102, 1, replace(UNIT, health=3)),))
    after = ENGINE.apply(survive, options(survive, ActionKind.ATTACK)[0]).state
    assert not after.players[1].discard and after.players[1].board[0].health == 1


def test_R06_01_R06_03_leader_attack_once_versus_amulet() -> None:
    state = fixture(field=(card(101, 0), card(102, 0, AMULET)), enemy=(card(103, 1, AMULET),))
    assert [action.target for action in options(state, ActionKind.ATTACK)] == [Target(1)]
    attacked = ENGINE.apply(state, options(state, ActionKind.ATTACK)[0]).state
    assert attacked.players[1].health == 18 and not options(attacked, ActionKind.ATTACK)
    lethal = replace(state, players=(state.players[0], replace(state.players[1], health=2)))
    finished = ENGINE.apply(lethal, options(lethal, ActionKind.ATTACK)[0]).state
    assert finished.phase == Phase.FINISHED and finished.outcome is not None
    assert finished.outcome.winner == 0 and ENGINE.legal_actions(finished, 0) == ()
    fresh = fixture(field=(replace(card(101, 0), entered_turn=7),))
    assert not options(fresh, ActionKind.ATTACK)


@pytest.mark.parametrize(("keyword", "leader"), [(Keyword.RUSH, False), (Keyword.STORM, True)])
def test_R09_01_rush_and_storm(keyword: Keyword, leader: bool) -> None:
    unit = replace(UNIT, keywords=frozenset({keyword}))
    state = fixture(field=(replace(card(101, 0, unit), entered_turn=7),), enemy=(card(102, 1),))
    targets = [action.target for action in options(state, ActionKind.ATTACK)]
    assert Target(1, 0) in targets
    assert (Target(1) in targets) is leader


def test_R09_02_ward_restricts_attack_targets() -> None:
    ward = replace(UNIT, keywords=frozenset({Keyword.WARD}))
    state = fixture(
        field=(card(101, 0),), enemy=(card(102, 1), card(103, 1, ward), card(104, 1, ward))
    )
    assert [action.target for action in options(state, ActionKind.ATTACK)] == [
        Target(1, 1),
        Target(1, 2),
    ]
    with pytest.raises(ValueError, match="選べません"):
        ENGINE.apply(state, Action(0, state.decision, ActionKind.ATTACK, 0, Target(1)))


def test_barrier_and_bane_on_zero_actual_damage() -> None:
    bane = replace(UNIT, keywords=frozenset({Keyword.BANE}))
    shield = replace(UNIT, health=4, keywords=frozenset({Keyword.BARRIER}))
    state = fixture(field=(card(101, 0, bane),), enemy=(card(102, 1, shield),))
    result = ENGINE.apply(state, options(state, ActionKind.ATTACK)[0])
    assert result.events[1].amount == 0 and not result.state.players[1].board
    safe = fixture(field=(card(101, 0),), enemy=(card(102, 1, shield),))
    result = ENGINE.apply(safe, options(safe, ActionKind.ATTACK)[0])
    assert result.state.players[1].board[0].barrier_used
    assert result.state.players[1].board[0].health == 4
    assert Keyword.BARRIER not in ENGINE.observe(result.state, 0).players[1].board[0].keywords


def test_drain_caps_healing_and_blocks_overkill_branch() -> None:
    drain = replace(UNIT, keywords=frozenset({Keyword.DRAIN}))
    state = fixture(field=(card(101, 0, drain),), health=19)
    result = ENGINE.apply(state, options(state, ActionKind.ATTACK)[0])
    assert result.state.players[0].health == 20 and result.state.players[1].health == 18
    overkill = fixture(field=(card(101, 0, drain),), enemy=(card(102, 1, replace(UNIT, health=1)),))
    with pytest.raises(BattleUnsupportedError, match=r"R09\.90"):
        ENGINE.apply(overkill, options(overkill, ActionKind.ATTACK)[0])
    assert overkill.players[1].board[0].health == 1


@pytest.mark.parametrize(
    ("kind", "first", "unlock", "bonus"),
    [
        (ActionKind.EVOLVE, 0, 5, 2),
        (ActionKind.EVOLVE, 1, 4, 2),
        (ActionKind.SUPER_EVOLVE, 0, 7, 3),
        (ActionKind.SUPER_EVOLVE, 1, 6, 3),
    ],
)
def test_R07_01_to_R07_04_evolution_points_and_unlocks(
    kind: ActionKind, first: Seat, unlock: int, bonus: int
) -> None:
    waiting = fixture(first=first, turn=unlock - 1, field=(card(101, 0),))
    assert not options(waiting, kind)
    state = fixture(
        first=first,
        turn=unlock,
        field=(replace(card(101, 0), entered_turn=unlock), card(102, 0)),
        enemy=(card(103, 1),),
    )
    assert [(player.ep, player.sep) for player in state.players] == [(2, 2), (2, 2)]
    after = ENGINE.apply(state, options(state, kind)[0]).state
    player = after.players[0]
    assert player.board[0].attack == player.board[0].health == 2 + bonus
    assert (player.ep, player.sep) == ((1, 2) if kind == ActionKind.EVOLVE else (2, 1))
    assert not options(after, ActionKind.EVOLVE) and not options(after, ActionKind.SUPER_EVOLVE)
    targets = [action.target for action in options(after, ActionKind.ATTACK) if action.source == 0]
    assert targets == [Target(1, 0)]
    following = replace(after, players=(replace(player, turns_taken=unlock + 1), after.players[1]))
    assert [action.source for action in options(following, ActionKind.EVOLVE)] == [1]


def test_R06_90_R07_90_and_R08_90_stop_without_mutation() -> None:
    cases = (
        (fixture(field=(replace(card(101, 0), attacked_turn=7),)), ActionKind.EVOLVE, "R06.90"),
        (
            fixture(field=(replace(card(101, 0), evolution=Evolution.EVOLVED),)),
            ActionKind.SUPER_EVOLVE,
            "R07.90",
        ),
        (
            fixture(
                field=(replace(card(101, 0), evolution=Evolution.SUPER),),
                enemy=(card(102, 1),),
                enemy_health=1,
            ),
            ActionKind.ATTACK,
            "R08.90",
        ),
    )
    for state, kind, rule in cases:
        action = Action(
            0, state.decision, kind, 0, Target(1, 0) if kind == ActionKind.ATTACK else None
        )
        original = repr(state)
        with pytest.raises(BattleUnsupportedError) as error:
            ENGINE.apply(state, action)
        assert error.value.rule_id == rule
        assert repr(state) == original


def test_R07_05_super_defense_and_nonlethal_bonus() -> None:
    super_card = replace(card(101, 0), evolution=Evolution.SUPER)
    bane = replace(UNIT, keywords=frozenset({Keyword.BANE}))
    attacker = fixture(field=(super_card,), enemy=(card(102, 1, bane),))
    after = ENGINE.apply(attacker, options(attacker, ActionKind.ATTACK)[0]).state
    assert after.players[0].board[0].damage == 0 and after.players[1].health == 19
    heavy = replace(UNIT, attack=6, health=8)
    defender = fixture(
        field=(card(103, 0, heavy),), enemy=(replace(card(104, 1), evolution=Evolution.SUPER),)
    )
    after = ENGINE.apply(defender, options(defender, ActionKind.ATTACK)[0]).state
    assert not after.players[1].board


def test_R07_04_manual_points_share_turn_limit_and_reset() -> None:
    state = fixture(field=(card(101, 0), card(102, 0)))
    evolved = ENGINE.apply(state, options(state, ActionKind.EVOLVE)[0]).state
    assert not options(evolved, ActionKind.SUPER_EVOLVE)
    following = replace(
        evolved, players=(replace(evolved.players[0], turns_taken=8), evolved.players[1])
    )
    assert [action.source for action in options(following, ActionKind.SUPER_EVOLVE)] == [1]


def test_R16_01_effect_sequence_does_not_interleave_last_words() -> None:
    chained = replace(SPELL, abilities=(Ability(Trigger.SPELL, (HIT, DRAW)),))
    victim = replace(UNIT, abilities=(Ability(Trigger.LAST_WORDS, (HEAL,)),))
    state = fixture(hand=(card(101, 0, chained),), enemy=(card(102, 1, victim),), enemy_health=18)
    result = ENGINE.apply(state, options(state, ActionKind.PLAY)[0])
    assert [event.kind for event in result.events] == [
        EventKind.CARD_PLAYED,
        EventKind.DAMAGE,
        EventKind.DESTROYED,
        EventKind.CARD_DRAWN,
        EventKind.EFFECT_RESOLVED,
        EventKind.HEALED,
        EventKind.EFFECT_RESOLVED,
    ]
    assert result.state.players[1].health == 19
    other_view = ENGINE.observe_events(result.events, 1)
    owner_view = ENGINE.observe_events(result.events, 0)
    assert other_view[3].card is None and owner_view[3].card is not None
    assert other_view[0].card is not None and other_view[0].card.name == "雷の試験"
    assert "instance_id" not in repr(other_view)


def test_effect_target_lost_fails_closed() -> None:
    chained = replace(SPELL, abilities=(Ability(Trigger.SPELL, (HIT, HIT)),))
    state = fixture(hand=(card(101, 0, chained),), enemy=(card(102, 1),))
    with pytest.raises(BattleUnsupportedError, match=r"R16\.91"):
        ENGINE.apply(state, options(state, ActionKind.PLAY)[0])
    assert state.players[0].resource == 4 and len(state.players[1].board) == 1


def test_fanfare_resolves_for_selected_follower() -> None:
    unit = replace(UNIT, abilities=(Ability(Trigger.FANFARE, (HIT,)),))
    state = fixture(hand=(card(101, 0, unit),), enemy=(card(102, 1),))
    result = ENGINE.apply(state, options(state, ActionKind.PLAY)[0])
    assert result.state.players[0].board[0].definition == unit
    assert len(result.state.players[1].discard) == 1
    assert result.events[-1].kind == EventKind.EFFECT_RESOLVED


def test_single_turn_trigger_and_unknown_priority() -> None:
    end = replace(UNIT, abilities=(Ability(Trigger.TURN_END, (HEAL,)),))
    state = fixture(field=(card(101, 0, end),), health=16)
    after = ENGINE.apply(state, options(state, ActionKind.END_TURN)[0])
    assert after.events[0].kind == EventKind.HEALED
    assert after.state.players[0].health == 17 and after.state.active == 1
    many = fixture(field=(card(101, 0, end), card(102, 0, end)))
    with pytest.raises(BattleUnsupportedError, match=r"R16\.90"):
        ENGINE.apply(many, options(many, ActionKind.END_TURN)[0])
    start = replace(UNIT, abilities=(Ability(Trigger.TURN_START, (HEAL,)),))
    isolated = fixture(field=(card(101, 0, start),), health=16)
    trigger = resolve_turn_abilities(isolated, Trigger.TURN_START)
    assert trigger is not None and trigger.state.players[0].health == 17
    next_turn = fixture(enemy=(card(102, 1, start),))
    with pytest.raises(BattleUnsupportedError, match=r"R16\.92"):
        ENGINE.apply(next_turn, options(next_turn, ActionKind.END_TURN)[0])


@pytest.mark.parametrize(
    ("kind", "trigger"),
    [
        (ActionKind.EVOLVE, Trigger.EVOLVE),
        (ActionKind.SUPER_EVOLVE, Trigger.SUPER_EVOLVE),
        (ActionKind.SUPER_EVOLVE, Trigger.EVOLVE),
    ],
)
def test_individual_manual_evolution_triggers(kind: ActionKind, trigger: Trigger) -> None:
    unit = replace(UNIT, abilities=(Ability(trigger, (DRAW,)),))
    state = fixture(field=(card(101, 0, unit),))
    result = ENGINE.apply(state, options(state, kind)[0])
    assert len(result.state.players[0].hand) == 1
    dual = replace(
        unit, abilities=(Ability(Trigger.EVOLVE, (DRAW,)), Ability(Trigger.SUPER_EVOLVE, (DRAW,)))
    )
    both = fixture(field=(card(101, 0, dual),))
    with pytest.raises(BattleUnsupportedError, match=r"R16\.90"):
        ENGINE.apply(both, options(both, ActionKind.SUPER_EVOLVE)[0])


def test_private_hand_and_rng_do_not_affect_battle_candidates() -> None:
    state = fixture(hand=(card(101, 0, SPELL),), field=(card(102, 0),), enemy=(card(103, 1),))
    opponent = state.players[1]
    alternate = replace(
        state,
        players=(
            state.players[0],
            replace(
                opponent,
                hand=(replace(opponent.hand[0], definition=SPELL), *opponent.hand[1:]),
                deck=opponent.deck[::-1],
            ),
        ),
        rng_state=ENGINE.prepare_opening((DECK, DECK), 99).rng_state,
    )
    before, after = ENGINE.observe(state, 0), ENGINE.observe(alternate, 0)
    assert before == after
    assert [action.action_id for action in before.actions] == [
        action.action_id for action in after.actions
    ]
    action = options(state, ActionKind.PLAY)[0]
    repeat = fixture(hand=(card(101, 0, SPELL),), field=(card(102, 0),), enemy=(card(103, 1),))
    assert ENGINE.apply(state, action) == ENGINE.apply(repeat, action)
    assert repeat.players[1].board[0].health == 2

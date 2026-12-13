from dataclasses import replace

import pytest

from svwb_ai_lab.engine.battle import resolve_turn_abilities
from svwb_ai_lab.engine.core import GameEngine
from svwb_ai_lab.engine.effects import BattleUnsupportedError, abilities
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
    Selection,
    Target,
    Trigger,
)
from svwb_ai_lab.engine.profiles import official_profile
from svwb_ai_lab.engine.rules import Deck, Ruleset
from svwb_ai_lab.engine.zones import resolve_direct_summon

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


def test_R05_02_exact_spell_targets_and_fanfare_with_subject_shortage() -> None:
    spell = replace(SPELL, abilities=(Ability(Trigger.SPELL, (HIT,), target_count=2),))
    fanfare = replace(UNIT, abilities=(Ability(Trigger.FANFARE, (HIT,), target_count=2),))
    aura = replace(UNIT, keywords=frozenset({Keyword.AURA}))
    hand = (card(101, 0, spell), card(102, 0, fanfare))
    one = fixture(hand=hand, enemy=(card(201, 1), card(202, 1, aura)))
    assert options(one, ActionKind.PLAY) == (
        Action(0, one.decision, ActionKind.PLAY, 1, Target(1, 0)),
    )
    result = ENGINE.apply(one, options(one, ActionKind.PLAY)[0])
    assert result.state.players[1].board == (one.players[1].board[1],)
    none = fixture(hand=hand)
    assert options(none, ActionKind.PLAY) == (Action(0, none.decision, ActionKind.PLAY, 1),)
    three = fixture(hand=hand, enemy=tuple(card(200 + index, 1) for index in range(3)))
    groups = (
        (Target(1, 0), Target(1, 1)),
        (Target(1, 0), Target(1, 2)),
        (Target(1, 1), Target(1, 2)),
    )
    assert tuple(action.targets for action in options(three, ActionKind.PLAY)) == groups * 2
    chosen = options(three, ActionKind.PLAY)[1]
    result = ENGINE.apply(three, chosen)
    assert result.state.players[1].board == (three.players[1].board[1],)
    assert (
        tuple(event.kind for event in result.events[1:5])
        == (EventKind.DAMAGE,) * 2 + (EventKind.DESTROYED,) * 2
    )
    assert result.state.players[0].resource == three.players[0].resource - spell.cost
    for invalid in (
        replace(chosen, targets=(Target(1, 0), Target(1, 0))),
        replace(chosen, targets=(Target(1, 1), Target(1, 0))),
        replace(chosen, targets=(Target(1, 0), Target(1, 8))),
        replace(chosen, targets=(Target(1, 0), Target(0, 1))),
        replace(chosen, targets=(Target(1, 0), Target(1, True))),
        replace(chosen, target=Target(1, 0)),
    ):
        with pytest.raises(ValueError):
            ENGINE.apply(three, invalid)
    assert ENGINE.apply(three, chosen) == result


def test_additional_choices_pause_privately_replay_and_discard_old_actions() -> None:
    optional_hit = replace(HIT, selection=Selection(0, 1))
    required_hit = replace(HIT, selection=Selection(1, 1))
    spell = replace(SPELL, abilities=(Ability(Trigger.SPELL, (DRAW, required_hit, optional_hit)),))
    state = fixture(hand=(card(101, 0, spell),), enemy=(card(201, 1), card(202, 1)))
    play = options(state, ActionKind.PLAY)[0]
    first = ENGINE.apply(state, play)
    assert first.state.phase == Phase.CHOICE and first.events == ()
    owner = ENGINE.observe(first.state, 0)
    assert owner.hand[0].card_id == state.players[0].deck[0].definition.card_id
    assert owner.players[0].resource == 2
    assert [action.targets for action in options(first.state, ActionKind.SELECT)] == [
        (Target(1, 0),),
        (Target(1, 1),),
    ]
    first_pick = options(first.state, ActionKind.SELECT)[0]
    for invalid in (play, replace(first_pick, targets=()), replace(first_pick, actor=1)):
        with pytest.raises(ValueError):
            ENGINE.apply(first.state, invalid)
    second = ENGINE.apply(first.state, first_pick)
    assert second.events == ()
    other_view = ENGINE.observe(state, 1)
    assert ENGINE.observe(first.state, 1) == ENGINE.observe(second.state, 1) == other_view
    assert [action.action_id for action in other_view.actions] == [
        action.action_id for action in ENGINE.legal_actions(second.state, 1)
    ]
    assert [action.targets for action in options(second.state, ActionKind.SELECT)] == [
        (),
        (Target(1, 0),),
    ]
    with pytest.raises(ValueError):
        ENGINE.apply(second.state, first_pick)
    skip = options(second.state, ActionKind.SELECT)[0]
    final = ENGINE.apply(second.state, skip)
    assert final.state.phase == Phase.TURN and final.state.continuation is None
    assert final.state.decision == state.decision + 1
    assert first_pick.choice_step == 1 and skip.choice_step == 2
    assert final.state.players[0].hand == (state.players[0].deck[0],)
    assert final.state.players[1].board == (state.players[1].board[1],)
    assert sum(event.kind == EventKind.CARD_DRAWN for event in final.events) == 1
    assert [
        event.card
        for event in ENGINE.observe_events(final.events, 1)
        if event.kind == EventKind.CARD_DRAWN
    ] == [None]
    assert (
        ENGINE.apply(ENGINE.apply(ENGINE.apply(state, play).state, first_pick).state, skip) == final
    )
    with pytest.raises(ValueError):
        ENGINE.apply(final.state, skip)
    conceded = ENGINE.apply(second.state, other_view.actions[0])
    assert conceded.state.players == state.players
    assert [event.kind for event in conceded.events] == [EventKind.FINISHED]


def test_choice_resume_failure_keeps_provisional_events_and_rng_uncommitted() -> None:
    random_hit = Effect(EffectKind.DAMAGE, 1, EffectTarget.RANDOM_ENEMY_FOLLOWER)
    hits_twice = (HIT, HIT)
    spell = replace(
        SPELL,
        abilities=(
            Ability(
                Trigger.SPELL, (random_hit, replace(HIT, selection=Selection(1, 1)), *hits_twice)
            ),
        ),
    )
    state = fixture(hand=(card(101, 0, spell),), enemy=(card(201, 1),))
    play = options(state, ActionKind.PLAY)[0]
    targeted = replace(play, target=Target(1, 0))
    paused = ENGINE.apply(state, targeted)
    snapshot = paused.state.continuation
    assert snapshot is not None and snapshot.staged.rng_state != state.rng_state
    pick = options(paused.state, ActionKind.SELECT)[0]
    with pytest.raises(BattleUnsupportedError, match=r"R16\.91"):
        ENGINE.apply(paused.state, pick)
    assert paused.events == () and paused.state.rng_state is state.rng_state
    assert paused.state.continuation is snapshot
    assert ENGINE.apply(state, targeted) == paused
    assert ENGINE.observe(paused.state, 1) == ENGINE.observe(state, 1)
    shortage = fixture(hand=state.players[0].hand, enemy=())
    choice_only = replace(
        spell, abilities=(Ability(Trigger.SPELL, (replace(HIT, selection=Selection(1, 1)),)),)
    )
    shortage = replace(
        shortage,
        players=(
            replace(shortage.players[0], hand=(card(101, 0, choice_only),)),
            shortage.players[1],
        ),
    )
    with pytest.raises(BattleUnsupportedError, match=r"R05\.90"):
        ENGINE.apply(shortage, options(shortage, ActionKind.PLAY)[0])


def test_choice_candidates_ignore_hidden_cards_rng_and_private_instance_ids() -> None:
    spell = replace(
        SPELL, abilities=(Ability(Trigger.SPELL, (replace(HIT, selection=Selection(1, 2)),)),)
    )
    state = fixture(hand=(card(101, 0, spell),), enemy=(card(201, 1), card(202, 1)))
    opponent = state.players[1]
    alternate = replace(
        state,
        players=(
            state.players[0],
            replace(
                opponent,
                hand=(replace(opponent.hand[0], definition=SPELL), *opponent.hand[1:]),
                deck=opponent.deck[::-1],
                board=tuple(
                    replace(unit, instance_id=500 - unit.instance_id) for unit in opponent.board
                ),
            ),
        ),
        rng_state=ENGINE.prepare_opening((DECK, DECK), 99).rng_state,
    )
    play = options(state, ActionKind.PLAY)[0]
    left = ENGINE.apply(state, play)
    right = ENGINE.apply(alternate, play)
    assert ENGINE.observe(left.state, 0) == ENGINE.observe(right.state, 0)
    assert [action.action_id for action in options(left.state, ActionKind.SELECT)] == [
        action.action_id for action in options(right.state, ActionKind.SELECT)
    ]
    assert left.events == right.events == ()


@pytest.mark.parametrize("kind", [ActionKind.EVOLVE, ActionKind.SUPER_EVOLVE])
def test_R06_90_after_attack_evolution_is_visible_as_unconfirmed(kind: ActionKind) -> None:
    state = fixture(field=(card(101, 0),))
    after = ENGINE.apply(state, options(state, ActionKind.ATTACK)[0]).state
    choices = ENGINE.observe(after, 0)
    (blocked,) = tuple(item for item in choices.blocked_actions if item.action.kind == kind)
    assert blocked.rule_id == "R06.90" and blocked.action not in choices.actions
    assert ENGINE.observe(after, 1).blocked_actions == ()
    with pytest.raises(BattleUnsupportedError, match=r"R06\.90"):
        ENGINE.apply(after, blocked.action)
    assert not ENGINE.observe(
        fixture(turn=1, field=(replace(card(101, 0), attacked_turn=1),)), 0
    ).blocked_actions


@pytest.mark.parametrize("trigger", [Trigger.ATTACK, Trigger.CLASH])
def test_R06_04_R07_06_super_destroys_enemy_with_attack_ability(trigger: Trigger) -> None:
    destroy = Effect(EffectKind.DESTROY, 1, EffectTarget.ATTACK_OPPONENT)
    attacker = replace(UNIT, abilities=(Ability(trigger, (destroy,)),))
    own = replace(card(101, 0, attacker), evolution=Evolution.SUPER)
    enemy = card(201, 1, replace(UNIT, health=20, attack=20))
    initial = fixture(field=(own,), enemy=(enemy,))
    result = ENGINE.apply(initial, options(initial, ActionKind.ATTACK)[0])
    assert result.state.players[1].health == 19
    assert result.state.players[0].board[0].health == own.health
    assert result.state.players[1].discard == (enemy,)
    assert [event.kind for event in result.events] == [
        EventKind.ATTACKED,
        EventKind.DESTROYED,
        EventKind.EFFECT_RESOLVED,
        EventKind.DAMAGE,
    ]
    normal = fixture(field=(replace(own, evolution=Evolution.BASE),), enemy=(enemy,))
    assert ENGINE.apply(normal, options(normal, ActionKind.ATTACK)[0]).state.players[1].health == 20
    lethal = fixture(field=(own,), enemy=(enemy,), enemy_health=1)
    with pytest.raises(BattleUnsupportedError, match=r"R08\.90"):
        ENGINE.apply(lethal, options(lethal, ActionKind.ATTACK)[0])
    assert lethal.players[1].board == (enemy,) and lethal.players[1].health == 1


def test_R06_04_clash_works_on_defender_and_before_damage_but_not_against_leader() -> None:
    ping = Effect(EffectKind.DAMAGE, 1, EffectTarget.ENEMY_LEADER)
    defender = replace(UNIT, abilities=(Ability(Trigger.CLASH, (ping,)),))
    state = fixture(field=(card(101, 0),), enemy=(card(201, 1, defender),))
    attack = options(state, ActionKind.ATTACK)[0]
    hit = ENGINE.apply(state, attack)
    assert [event.target for event in hit.events if event.kind == EventKind.DAMAGE] == [
        Target(0),
        Target(1, 0),
        Target(0, 0),
    ]
    face = ENGINE.apply(state, options(state, ActionKind.ATTACK)[1])
    assert [event.amount for event in face.events if event.kind == EventKind.DAMAGE] == [2]
    duplicate = replace(
        state,
        players=(replace(state.players[0], board=(card(101, 0, defender),)), state.players[1]),
    )
    with pytest.raises(BattleUnsupportedError, match=r"R16\.90"):
        ENGINE.apply(duplicate, attack)


def test_R07_05_R07_06_damage_and_ability_destruction_resistance() -> None:
    destroy = Effect(EffectKind.DESTROY, 1, EffectTarget.ATTACK_OPPONENT)
    attacker = replace(card(101, 0), evolution=Evolution.SUPER)
    defender = replace(UNIT, abilities=(Ability(Trigger.CLASH, (destroy,)),))
    state = fixture(field=(attacker,), enemy=(card(201, 1, defender),))
    result = ENGINE.apply(state, options(state, ActionKind.ATTACK)[0])
    assert result.state.players[0].board[0].damage == 0
    assert result.state.players[1].health == 19
    tough = fixture(field=(attacker,), enemy=(card(201, 1, replace(defender, health=8)),))
    result = ENGINE.apply(tough, options(tough, ActionKind.ATTACK)[0])
    assert result.state.players[1].health == 20 and result.state.players[1].board[0].health == 3
    enemy_last_words = replace(defender, abilities=(Ability(Trigger.LAST_WORDS, (HEAL,)),))
    pending = fixture(field=(attacker,), enemy=(card(201, 1, enemy_last_words),))
    with pytest.raises(BattleUnsupportedError, match=r"R08\.90"):
        ENGINE.apply(pending, options(pending, ActionKind.ATTACK)[0])


@pytest.mark.parametrize("keyword", [Keyword.STEALTH, Keyword.INTIMIDATE])
def test_R09_02_stealth_or_intimidate_suppresses_ward(keyword: Keyword) -> None:
    disabled = replace(UNIT, keywords=frozenset({keyword, Keyword.WARD}))
    state = fixture(field=(card(101, 0),), enemy=(card(201, 1, disabled), card(202, 1)))
    assert [action.target for action in options(state, ActionKind.ATTACK)] == [
        Target(1, 1),
        Target(1),
    ]
    with pytest.raises(ValueError):
        ENGINE.apply(state, Action(0, state.decision, ActionKind.ATTACK, 0, Target(1, 0)))
    active = replace(UNIT, keywords=frozenset({Keyword.WARD}))
    only_ward = replace(
        state,
        players=(
            state.players[0],
            replace(state.players[1], board=(*state.players[1].board, card(203, 1, active))),
        ),
    )
    assert [action.target for action in options(only_ward, ActionKind.ATTACK)] == [Target(1, 2)]


def test_stealth_removal_on_attack_and_dealing_ability_damage() -> None:
    ping = Effect(EffectKind.DAMAGE, 1, EffectTarget.ENEMY_LEADER)
    hidden = replace(UNIT, keywords=frozenset({Keyword.STEALTH}))
    fanfare = replace(hidden, abilities=(Ability(Trigger.FANFARE, (ping,)),))
    state = fixture(field=(card(101, 0, hidden),), hand=(card(102, 0, fanfare),))
    attacked = ENGINE.apply(state, options(state, ActionKind.ATTACK)[0]).state
    assert not attacked.players[0].board[0].has_stealth
    played = ENGINE.apply(state, options(state, ActionKind.PLAY)[0]).state
    assert played.players[0].board[0].has_stealth and not played.players[0].board[1].has_stealth
    random_hit = Effect(EffectKind.DAMAGE, 1, EffectTarget.RANDOM_ENEMY_FOLLOWER)
    shield = replace(UNIT, keywords=frozenset({Keyword.BARRIER}))
    blocked = fixture(
        hand=(card(103, 0, replace(hidden, abilities=(Ability(Trigger.FANFARE, (random_hit,)),))),),
        enemy=(card(201, 1, shield),),
    )
    with pytest.raises(BattleUnsupportedError, match=r"R09\.91"):
        ENGINE.apply(blocked, options(blocked, ActionKind.PLAY)[0])


def test_R09_03_aura_is_eligible_for_random_effects_and_randomness_is_replayable() -> None:
    aura = replace(UNIT, keywords=frozenset({Keyword.AURA}))
    random_hit = Effect(EffectKind.DAMAGE, 1, EffectTarget.RANDOM_ENEMY_FOLLOWER)
    spell = replace(SPELL, abilities=(Ability(Trigger.SPELL, (random_hit,)),))
    state = fixture(hand=(card(101, 0, spell),), enemy=(card(201, 1, aura),))
    play = options(state, ActionKind.PLAY)[0]
    result = ENGINE.apply(state, play)
    assert (
        result.state.players[1].board[0].health == 1 and state.rng_state != result.state.rng_state
    )
    assert result == ENGINE.apply(state, play)
    no_cards = fixture(hand=state.players[0].hand)
    assert ENGINE.apply(no_cards, play).state.rng_state is no_cards.rng_state


def test_R09_04_barrier_applies_once_and_uncertain_super_interaction_stops() -> None:
    shield = replace(UNIT, health=4, keywords=frozenset({Keyword.BARRIER}))
    multi = replace(SPELL, abilities=(Ability(Trigger.SPELL, (HIT, HIT)),))
    target = card(201, 1, shield)
    state = fixture(hand=(card(101, 0, multi),), enemy=(target,))
    transition = ENGINE.apply(state, options(state, ActionKind.PLAY)[0])
    assert [row.amount for row in transition.events if row.kind == EventKind.DAMAGE] == [0, 2]
    attacker = replace(card(101, 0, shield), evolution=Evolution.SUPER)
    blocked = fixture(field=(attacker,), enemy=(target,))
    with pytest.raises(BattleUnsupportedError, match=r"R16\.90"):
        ENGINE.apply(blocked, options(blocked, ActionKind.ATTACK)[0])
    assert not blocked.players[0].board[0].barrier_used


def test_R10_01_banish_does_not_trigger_last_words() -> None:
    banish = Effect(EffectKind.BANISH, 1, EffectTarget.CHOSEN_FOLLOWER)
    spell = replace(SPELL, abilities=(Ability(Trigger.SPELL, (banish,)),))
    target = card(201, 1, replace(UNIT, abilities=(Ability(Trigger.LAST_WORDS, (HEAL,)),)))
    state = fixture(hand=(card(101, 0, spell),), enemy=(target,), enemy_health=17)
    result = ENGINE.apply(state, options(state, ActionKind.PLAY)[0])
    assert not result.state.players[1].discard and result.state.players[1].banished == (target,)
    assert result.state.players[1].health == 17
    assert [event.kind for event in result.events] == [
        EventKind.CARD_PLAYED,
        EventKind.BANISHED,
        EventKind.EFFECT_RESOLVED,
    ]


def test_R10_02_end_trigger_condition_uses_turn_end_snapshot() -> None:
    watcher = replace(
        UNIT, abilities=(Ability(Trigger.TURN_END, (DRAW,), leader_health_at_most=17),)
    )
    downswing = replace(
        UNIT, abilities=(Ability(Trigger.TURN_END, (Effect(EffectKind.DAMAGE, 1),)),)
    )
    state = fixture(field=(card(101, 0, downswing), card(102, 0, watcher)), health=18)
    result = ENGINE.apply(state, options(state, ActionKind.END_TURN)[0])
    assert result.state.players[0].health == 17 and result.state.players[0].hand == ()
    starts_eligible = fixture(field=(card(102, 0, watcher),), health=17)
    result = ENGINE.apply(starts_eligible, options(starts_eligible, ActionKind.END_TURN)[0])
    assert len(result.state.players[0].hand) == 1
    both = fixture(field=state.players[0].board, health=17)
    with pytest.raises(BattleUnsupportedError, match=r"R16\.90"):
        ENGINE.apply(both, options(both, ActionKind.END_TURN)[0])


def test_R16_01_effect_created_triggers_resolve_in_successive_windows() -> None:
    enemy_hit = Effect(EffectKind.DAMAGE, 1, EffectTarget.RANDOM_ENEMY_FOLLOWER)
    a = replace(
        UNIT,
        health=1,
        name="第一の装置",
        abilities=(Ability(Trigger.LAST_WORDS, (enemy_hit, HEAL)),),
    )
    b = replace(
        UNIT, health=1, name="第二の装置", abilities=(Ability(Trigger.LAST_WORDS, (DRAW,)),)
    )
    state = fixture(hand=(card(101, 0, SPELL),), field=(card(102, 0, b),), enemy=(card(201, 1, a),))
    result = ENGINE.apply(state, options(state, ActionKind.PLAY)[0])
    cards = [
        event.public_card for event in result.events if event.kind == EventKind.EFFECT_RESOLVED
    ]
    assert [source.definition.name for source in cards if source is not None] == [
        SPELL.name,
        a.name,
        b.name,
    ]
    assert result.state.players[0].hand == (state.players[0].deck[0],)
    assert not result.state.players[0].board and not result.state.players[1].board


def test_R05_90_multiple_on_play_selections_are_reported_as_blocked() -> None:
    source = replace(
        UNIT,
        abilities=(Ability(Trigger.FANFARE, (HIT,)), Ability(Trigger.FANFARE, (HIT, DRAW))),
    )
    state = fixture(hand=(card(101, 0, source),), enemy=(card(201, 1),))
    view = ENGINE.observe(state, 0)
    (blocked,) = view.blocked_actions
    assert blocked.action.kind == ActionKind.PLAY and blocked.rule_id == "R05.90"
    assert not options(state, ActionKind.PLAY)
    with pytest.raises(BattleUnsupportedError, match=r"R05\.90"):
        ENGINE.apply(state, blocked.action)


def test_R10_03_registration_distinguishes_ep_and_sep_without_guessing_order() -> None:
    both = replace(
        UNIT, abilities=(Ability(Trigger.SUPER_EVOLVE, (HEAL,)), Ability(Trigger.EVOLVE, (DRAW,)))
    )
    source = card(101, 0, both)
    triggers = (Trigger.EVOLVE, Trigger.SUPER_EVOLVE)
    assert {item.ability.trigger for item in abilities(source, triggers)} == set(triggers)
    state = fixture(field=(source,), health=16)
    evolved = ENGINE.apply(state, options(state, ActionKind.EVOLVE)[0])
    assert evolved.state.players[0].health == 16 and len(evolved.state.players[0].hand) == 1
    with pytest.raises(BattleUnsupportedError, match=r"R16\.90"):
        ENGINE.apply(state, options(state, ActionKind.SUPER_EVOLVE)[0])
    assert state.players[0].board == (source,) and state.players[0].sep == 2


def test_R08_90_super_attack_kill_cannot_commit_tail_effects_at_an_unconfirmed_boundary() -> None:
    destroy = Effect(EffectKind.DESTROY, 1, EffectTarget.ATTACK_OPPONENT)
    unit = replace(UNIT, abilities=(Ability(Trigger.ATTACK, (destroy, DRAW)),))
    state = fixture(
        field=(replace(card(101, 0, unit), evolution=Evolution.SUPER),), enemy=(card(201, 1),)
    )
    untouched = ENGINE.observe(state, 1)
    with pytest.raises(BattleUnsupportedError, match=r"R08\.90"):
        ENGINE.apply(state, options(state, ActionKind.ATTACK)[0])
    assert ENGINE.observe(state, 1) == untouched and state.players[0].hand == ()


@pytest.mark.parametrize("actor", [0, 1])
def test_R08_03_simultaneous_lethal_attack_ability_awards_nonactive_player(actor: Seat) -> None:
    both = Effect(EffectKind.DAMAGE, 1, EffectTarget.BOTH_LEADERS)
    attacker = replace(UNIT, abilities=(Ability(Trigger.ATTACK, (both,)),))
    state = fixture(health=1, enemy_health=1, field=(card(101, 0, attacker),))
    if actor == 1:
        first, second = state.players
        state = replace(
            state,
            active=1,
            players=(replace(first, board=()), replace(second, board=(card(101, 1, attacker),))),
        )
    action = next(
        item for item in ENGINE.legal_actions(state, actor) if item.kind == ActionKind.ATTACK
    )
    result = ENGINE.apply(state, action)
    assert result.state.outcome is not None and result.state.outcome.winner == 1 - actor
    assert [player.health for player in result.state.players] == [0, 0]
    assert [event.kind for event in result.events] == [
        EventKind.ATTACKED,
        EventKind.LEADERS_DAMAGED,
        EventKind.EFFECT_RESOLVED,
        EventKind.FINISHED,
    ]
    assert ENGINE.legal_actions(result.state, actor) == ()


def test_R08_03_simultaneous_lethal_with_effect_tail_stops_for_order() -> None:
    both = Effect(EffectKind.DAMAGE, 1, EffectTarget.BOTH_LEADERS)
    attacker = replace(UNIT, abilities=(Ability(Trigger.ATTACK, (both, DRAW)),))
    state = fixture(health=1, enemy_health=1, field=(card(101, 0, attacker),))
    with pytest.raises(BattleUnsupportedError, match=r"R16\.90"):
        ENGINE.apply(state, options(state, ActionKind.ATTACK)[0])
    assert all(player.health == 1 for player in state.players)


def test_R04_04_R10_01_generated_cards_only_use_open_slots_and_skip_fanfare() -> None:
    token = replace(UNIT, token=True, abilities=(Ability(Trigger.FANFARE, (DRAW,)),))
    summon = Effect(EffectKind.SUMMON, 2, EffectTarget.OWN_BOARD, card=token)
    spell = replace(SPELL, abilities=(Ability(Trigger.SPELL, (summon,)),))
    field = tuple(card(200 + index, 0) for index in range(4))
    state = fixture(hand=(card(101, 0, spell),), field=field)
    result = ENGINE.apply(state, options(state, ActionKind.PLAY)[0])
    assert result.state.players[0].board[:4] == field
    added = result.state.players[0].board[4]
    assert added.instance_id > field[-1].instance_id and added.entered_turn == 7
    assert added.definition == token
    assert len(result.state.players[0].discard) == 1 and not result.state.players[0].hand
    assert not any(action.source == 4 for action in options(result.state, ActionKind.ATTACK))
    assert [event.kind for event in result.events] == [
        EventKind.CARD_PLAYED,
        EventKind.SUMMONED,
        EventKind.EFFECT_RESOLVED,
    ]
    full = fixture(hand=state.players[0].hand, field=(*field, card(204, 0)))
    overflow = ENGINE.apply(full, options(full, ActionKind.PLAY)[0]).state
    assert (
        overflow.players[0].board == full.players[0].board and len(overflow.players[0].discard) == 1
    )
    assert (
        overflow.next_instance_id is full.next_instance_id and overflow.rng_state is full.rng_state
    )
    assert ENGINE.apply(state, options(state, ActionKind.PLAY)[0]) == result


def test_R15_02_R10_01_direct_summon_moves_real_copies_with_no_pp_or_fanfare() -> None:
    eligible = replace(UNIT, direct_summon_turn=7, abilities=(Ability(Trigger.FANFARE, (DRAW,)),))
    other = replace(eligible, card_id="other", copy_group="distinct")
    waiting = replace(eligible, direct_summon_turn=8)
    deck = (
        card(201, 0, eligible),
        card(202, 0, other),
        card(203, 0, eligible),
        card(204, 0, waiting),
    )
    state = fixture()
    state = replace(state, players=(replace(state.players[0], deck=deck), state.players[1]))
    result, events = resolve_direct_summon(state, 0, PROFILE.battle_rules.field_limit)
    assert {unit.definition.copy_group for unit in result.players[0].board} == {"unit", "distinct"}
    assert {unit.instance_id for unit in (*result.players[0].board, *result.players[0].deck)} == {
        201,
        202,
        203,
        204,
    }
    assert deck[3] in result.players[0].deck
    assert (
        result.players[0].hand == state.players[0].hand
        and result.players[0].resource == state.players[0].resource
    )
    assert (
        result.rng_state != state.rng_state
        and [event.kind for event in events] == [EventKind.DIRECT_SUMMONED] * 2
    )
    assert resolve_direct_summon(state, 0, 5) == (result, events)
    assert result.decision == state.decision + 1
    with pytest.raises(ValueError, match="1回"):
        resolve_direct_summon(result, 0, 5)
    assert all(event.card is not None for event in ENGINE.observe_events(events, 1))


def test_R15_02_R15_91_full_board_and_multiple_entrants_do_not_trim_deck_on_failure() -> None:
    eligible = replace(UNIT, direct_summon_turn=7)
    other = replace(eligible, card_id="other", copy_group="distinct")
    ordered = (card(201, 0, eligible), card(202, 0, other))
    field = tuple(card(300 + index, 0) for index in range(5))
    state = fixture(field=field)
    state = replace(state, players=(replace(state.players[0], deck=ordered), state.players[1]))
    full, events = resolve_direct_summon(state, 0, 5)
    assert events == () and full.players[0].deck is ordered and full.rng_state is state.rng_state
    assert ENGINE.observe(full, 1) == ENGINE.observe(state, 1)
    with pytest.raises(ValueError, match="1回"):
        resolve_direct_summon(full, 0, 5)
    partial = replace(state, players=(replace(state.players[0], board=field[:4]), state.players[1]))
    with pytest.raises(BattleUnsupportedError, match=r"R15\.91"):
        resolve_direct_summon(partial, 0, 5)
    assert partial.players[0].deck is ordered and partial.rng_state is state.rng_state
    with pytest.raises(ValueError):
        resolve_direct_summon(state, 1, 5)
    direct_engine = GameEngine(RULES, (eligible,), PROFILE.battle_rules)
    with pytest.raises(BattleUnsupportedError, match=r"R16\.92"):
        direct_engine.new_game((DECK, DECK), 7)


def test_R15_01_transformation_replaces_in_place_without_inherited_state_or_triggers() -> None:
    result_def = replace(UNIT, card_id="result", abilities=(Ability(Trigger.FANFARE, (DRAW,)),))
    morph = Effect(EffectKind.TRANSFORM, 1, EffectTarget.SOURCE_FOLLOWER, card=result_def)
    source = replace(
        UNIT,
        abilities=(Ability(Trigger.TURN_START, (morph,)), Ability(Trigger.LAST_WORDS, (DRAW,))),
    )
    changing = replace(card(101, 0, source), damage=1, attacked_turn=7, barrier_granted=True)
    field = (card(102, 0), changing, card(103, 0))
    state = fixture(field=field)
    result = resolve_turn_abilities(state, Trigger.TURN_START, 5)
    assert result is not None
    player = result.state.players[0]
    changed = player.board[1]
    assert (player.board[0], player.board[2]) == (field[0], field[2])
    assert changed.definition == result_def and changed.instance_id != changing.instance_id
    assert (
        changed.health == result_def.health
        and changed.attacked_turn is None
        and not changed.has_barrier
    )
    assert player.discard == player.hand == ()
    assert not any(action.source == 1 for action in options(result.state, ActionKind.ATTACK))
    next_state = replace(
        result.state, players=(replace(player, turns_taken=8), result.state.players[1])
    )
    assert any(action.source == 1 for action in options(next_state, ActionKind.ATTACK))
    assert [event.kind for event in result.events] == [
        EventKind.TRANSFORMED,
        EventKind.EFFECT_RESOLVED,
    ]
    with_target = replace(
        result.state,
        players=(player, replace(result.state.players[1], board=(card(201, 1),))),
    )
    (evolve,) = tuple(
        action for action in options(with_target, ActionKind.EVOLVE) if action.source == 1
    )
    evolved = ENGINE.apply(with_target, evolve).state
    (blocked,) = tuple(
        item for item in ENGINE.observe(evolved, 0).blocked_actions if item.rule_id == "R15.90"
    )
    assert blocked.action not in options(evolved, ActionKind.ATTACK)
    with pytest.raises(BattleUnsupportedError, match=r"R15\.90"):
        ENGINE.apply(evolved, blocked.action)


def test_R15_90_R16_91_transformed_target_does_not_redirect_old_selection_silently() -> None:
    morph = Effect(EffectKind.TRANSFORM, 1, EffectTarget.CHOSEN_FOLLOWER, card=UNIT)
    spell = replace(SPELL, abilities=(Ability(Trigger.SPELL, (morph, HIT)),))
    state = fixture(hand=(card(101, 0, spell),), enemy=(card(201, 1),))
    action = options(state, ActionKind.PLAY)[0]
    with pytest.raises(BattleUnsupportedError, match=r"R16\.91"):
        ENGINE.apply(state, action)
    assert state.next_instance_id is None and state.players[0].resource == 4
    evolved = replace(state.players[1].board[0], evolution=Evolution.EVOLVED)
    started = replace(
        state, players=(state.players[0], replace(state.players[1], board=(evolved,)))
    )
    with pytest.raises(BattleUnsupportedError, match=r"R15\.90"):
        ENGINE.apply(started, action)


def test_R09_04_leader_barrier_absorbs_once_without_drain_heal() -> None:
    drain = replace(UNIT, keywords=frozenset({Keyword.DRAIN}))
    state = fixture(field=(card(101, 0, drain), card(102, 0)), health=17, enemy_health=8)
    state = replace(state, players=(state.players[0], replace(state.players[1], barrier=True)))
    assert ENGINE.observe(state, 0).players[1].barrier
    first = ENGINE.apply(state, options(state, ActionKind.ATTACK)[0])
    assert first.events[1].amount == 0 and first.state.players[1].health == 8
    assert first.state.players[0].health == 17 and not first.state.players[1].barrier
    second = ENGINE.apply(first.state, options(first.state, ActionKind.ATTACK)[0])
    assert second.events[1].amount == 2 and second.state.players[1].health == 6


def test_R09_04_R08_03_simultaneous_damage_checks_actual_health_after_barrier() -> None:
    wave = Effect(EffectKind.DAMAGE, 1, EffectTarget.BOTH_LEADERS)
    spell = replace(SPELL, abilities=(Ability(Trigger.SPELL, (wave,)),))
    state = fixture(hand=(card(101, 0, spell),), health=1, enemy_health=1)
    state = replace(state, players=(replace(state.players[0], barrier=True), state.players[1]))
    result = ENGINE.apply(state, options(state, ActionKind.PLAY)[0])
    assert result.events[1].amounts == (0, 1)
    assert not result.state.players[0].barrier
    assert result.state.outcome is not None and result.state.outcome.winner == 0
    unprotected = fixture(hand=state.players[0].hand, health=1, enemy_health=1)
    with pytest.raises(BattleUnsupportedError, match=r"R08\.03"):
        ENGINE.apply(unprotected, options(unprotected, ActionKind.PLAY)[0])


def test_R07_06_R09_04_barrier_prevents_super_bonus_even_at_one_health() -> None:
    attacker = replace(card(101, 0), evolution=Evolution.SUPER)
    state = fixture(field=(attacker,), enemy=(card(201, 1),), enemy_health=1)
    state = replace(state, players=(state.players[0], replace(state.players[1], barrier=True)))
    result = ENGINE.apply(state, options(state, ActionKind.ATTACK)[0])
    assert result.state.players[1].health == 1 and not result.state.players[1].barrier
    assert result.state.outcome is None and result.events[-1].target == Target(1)
    assert result.events[-1].amount == 0


def test_R16_05_attack_barrier_resolves_before_defensive_clash_damage() -> None:
    shield = Effect(EffectKind.GRANT_BARRIER, 1, EffectTarget.SOURCE_FOLLOWER)
    hit = Effect(EffectKind.DAMAGE, 3, EffectTarget.ATTACK_OPPONENT)
    attacker = replace(UNIT, health=5, abilities=(Ability(Trigger.ATTACK, (shield,)),))
    defender = replace(UNIT, health=5, abilities=(Ability(Trigger.CLASH, (hit,)),))
    state = fixture(field=(card(101, 0, attacker),), enemy=(card(201, 1, defender),))
    action = options(state, ActionKind.ATTACK)[0]
    result = ENGINE.apply(state, action)
    assert result.events[1].kind == EventKind.BARRIER_GRANTED
    assert [event.amount for event in result.events if event.kind == EventKind.DAMAGE] == [0, 2, 2]
    assert result.state.players[0].board[0].health == 3
    assert not result.state.players[0].board[0].has_barrier
    variant = replace(attacker, abilities=(Ability(Trigger.CLASH, (shield,)),))
    ambiguous = fixture(field=(card(101, 0, variant),), enemy=state.players[1].board)
    with pytest.raises(BattleUnsupportedError, match=r"R16\.90"):
        ENGINE.apply(ambiguous, action)


def test_R09_92_granting_an_existing_barrier_stops_without_charging_pp() -> None:
    shield = Effect(EffectKind.GRANT_BARRIER, 1)
    spell = replace(SPELL, abilities=(Ability(Trigger.SPELL, (shield,)),))
    state = fixture(hand=(card(101, 0, spell),))
    action = options(state, ActionKind.PLAY)[0]
    positive = ENGINE.apply(state, action)
    assert positive.events[1].kind == EventKind.BARRIER_GRANTED
    assert positive.state.players[0].barrier
    shielded = replace(state, players=(replace(state.players[0], barrier=True), state.players[1]))
    with pytest.raises(BattleUnsupportedError, match=r"R09\.92"):
        ENGINE.apply(shielded, action)
    assert shielded.players[0].resource == state.players[0].resource


def test_R10_02_start_and_end_conditions_use_the_declared_board_snapshot() -> None:
    qualified = Ability(Trigger.TURN_END, (DRAW,), requires_evolution=Evolution.EVOLVED)
    start = Ability(Trigger.TURN_START, (HEAL,), leader_health_at_most=17)
    source = replace(UNIT, abilities=(qualified, start))
    base = fixture(field=(card(101, 0, source),), health=17)
    assert resolve_turn_abilities(base, Trigger.TURN_END) is None
    ending = fixture(field=(replace(card(101, 0, source), evolution=Evolution.EVOLVED),), health=17)
    assert ENGINE.apply(ending, options(ending, ActionKind.END_TURN)[0]).state.players[0].hand
    starting = resolve_turn_abilities(base, Trigger.TURN_START)
    assert starting is not None and starting.state.players[0].health == 18
    unqualified = fixture(field=base.players[0].board, health=18)
    assert resolve_turn_abilities(unqualified, Trigger.TURN_START) is None


@pytest.mark.parametrize("unsupported", [False, True])
def test_choice_sequences_publish_pp_rng_and_terminal_events_only_on_success(
    unsupported: bool,
) -> None:
    ping = Effect(EffectKind.DAMAGE, 1, EffectTarget.RANDOM_ENEMY_FOLLOWER)
    optional = replace(HIT, amount=1, selection=Selection(0, 1))
    finish = Effect(EffectKind.DAMAGE, 1, EffectTarget.ENEMY_LEADER)
    extra = (DRAW,) if unsupported else ()
    spell = replace(
        SPELL, abilities=(Ability(Trigger.SPELL, (ping, optional, optional, finish, *extra)),)
    )
    state = fixture(
        hand=(card(101, 0, spell),), enemy=(card(201, 1, replace(UNIT, health=5)),), enemy_health=1
    )
    first = ENGINE.apply(state, options(state, ActionKind.PLAY)[0])
    choose = options(first.state, ActionKind.SELECT)[0]
    second = ENGINE.apply(first.state, choose)
    final_choice = options(second.state, ActionKind.SELECT)[-1]
    assert first.events == second.events == () and second.state.rng_state is state.rng_state
    assert ENGINE.observe(second.state, 1) == ENGINE.observe(state, 1)
    assert second.state.players[0].resource == state.players[0].resource == 4
    assert ENGINE.observe(second.state, 0).players[0].resource == 2
    with pytest.raises(ValueError):
        ENGINE.apply(second.state, choose)
    if unsupported:
        with pytest.raises(BattleUnsupportedError, match=r"R16\.90"):
            ENGINE.apply(second.state, final_choice)
        assert ENGINE.apply(first.state, choose) == second
    else:
        final = ENGINE.apply(second.state, final_choice)
        assert final.state.phase == Phase.FINISHED and final.state.players[0].resource == 2
        assert (
            final.state.rng_state != state.rng_state and final.state.decision == state.decision + 1
        )
        assert final.state.players[1].board[0].health == 3
        assert final.events[-1].kind == EventKind.FINISHED
        assert ENGINE.apply(second.state, final_choice) == final


def test_R08_02_single_empty_effect_draw_loses_but_conflicting_tail_is_blocked() -> None:
    spell = replace(SPELL, abilities=(Ability(Trigger.SPELL, (DRAW,)),))
    start = fixture(hand=(card(101, 0, spell),))
    own, rival = start.players
    last = replace(start, players=(replace(own, deck=own.deck[:1]), rival))
    after = ENGINE.apply(last, options(last, ActionKind.PLAY)[0])
    assert after.state.outcome is None and after.state.players[0].deck == ()
    empty = replace(start, players=(replace(own, deck=()), rival))
    finished = ENGINE.apply(empty, options(empty, ActionKind.PLAY)[0])
    assert finished.state.outcome is not None
    assert finished.state.outcome.winner == 1 and finished.state.outcome.reason == "empty_deck"
    assert EventKind.CARD_DRAWN not in {event.kind for event in finished.events}
    sequence = replace(spell, abilities=(Ability(Trigger.SPELL, (DRAW, HEAL)),))
    ambiguous = replace(
        empty, players=(replace(empty.players[0], hand=(card(101, 0, sequence),)), rival)
    )
    with pytest.raises(BattleUnsupportedError, match=r"R16\.90"):
        ENGINE.apply(ambiguous, options(ambiguous, ActionKind.PLAY)[0])
    assert ambiguous.players[0].resource == 4 and ambiguous.outcome is None

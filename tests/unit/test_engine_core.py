import csv
from dataclasses import FrozenInstanceError, replace
from graphlib import CycleError
from pathlib import Path
from random import Random
from typing import cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from svwb_ai_lab.engine.core import GameEngine, IllegalActionError
from svwb_ai_lab.engine.model import (
    Action,
    ActionKind,
    CardDefinition,
    EndReason,
    EventKind,
    Outcome,
    OutcomeKind,
    Phase,
    RandomState,
    Seat,
    SimulationStop,
)
from svwb_ai_lab.engine.rules import (
    Deck,
    RuleRequirement,
    Ruleset,
    RuleStatus,
    UnsupportedRulesError,
    validate_deck,
)
from svwb_ai_lab.engine.transitions import begin_mulligan, other_seat, submit_mulligan

RULES = Ruleset("trial", "1", frozenset({"red", "blue"}), 4, 2, 1, 3, 12, 2)
CATALOG = (
    CardDefinition("a", "1", "A", "a", None, 1, 1, 2),
    CardDefinition("a-alt", "1", "A", "a", None, 1, 1, 2),
    CardDefinition("b", "1", "B", "b", "red", 1, 2, 1),
    CardDefinition("c", "1", "C", "c", "blue", 2, 2, 2),
    CardDefinition("token", "1", "Token", "token", None, 0, 1, 1, token=True),
)
RED = Deck("red", ("a", "a-alt", "b", "b"))
BLUE = Deck("blue", ("c", "a", "c", "a-alt"))
DECKS = (RED, BLUE)
ENGINE = GameEngine(RULES, CATALOG)


def test_construction_accepts_size_faction_copy_groups_and_regular_cards() -> None:
    # R01.01.P–R01.04.P, parameterized analogue using the trial size and limit.
    assert validate_deck(RULES, CATALOG, RED) == (CATALOG[0], CATALOG[1], CATALOG[2], CATALOG[2])


@pytest.mark.parametrize(
    ("deck", "error"),
    [
        pytest.param(replace(RED, card_ids=("b",) * 3), "4枚が必要", id="R01.01.N-short"),
        pytest.param(replace(RED, card_ids=(*RED.card_ids, "b")), "4枚が必要", id="R01.01.N-long"),
        pytest.param(Deck("red", ("a", "a-alt", "b", "c")), "編成できない", id="R01.02.N"),
        pytest.param(Deck("red", ("a", "a-alt", "a", "b")), "同名上限", id="R01.03.N"),
        pytest.param(Deck("red", ("a", "a-alt", "b", "token")), "編成できない", id="R01.04.N"),
        pytest.param(Deck("red", ("a", "a-alt", "b", "missing")), "未知のカード", id="missing"),
        pytest.param(replace(RED, faction="invalid"), "未知のデッキクラスです", id="faction"),
    ],
)
def test_invalid_construction(deck: Deck, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        validate_deck(RULES, CATALOG, deck)


def test_requirement_closure_reports_unknown_missing_and_unimplemented() -> None:
    rules = replace(
        RULES,
        requirements=(
            RuleRequirement("entry", RuleStatus.VERIFIED, frozenset({"edge", "other", "draft"})),
            RuleRequirement("draft", RuleStatus.IMPLEMENTED),
            RuleRequirement("edge", RuleStatus.UNKNOWN, frozenset({"missing"})),
            RuleRequirement("other", RuleStatus.SPECIFIED),
        ),
        match_rules=frozenset({"entry"}),
    )
    with pytest.raises(UnsupportedRulesError) as error:
        GameEngine(rules, CATALOG).new_game(DECKS, seed=7)
    assert error.value.reasons == (
        ("draft", RuleStatus.IMPLEMENTED),
        ("edge", RuleStatus.UNKNOWN),
        ("entry", RuleStatus.UNSUPPORTED),
        ("missing", RuleStatus.UNKNOWN),
        ("other", RuleStatus.SPECIFIED),
    )


def test_dependencies_reject_cycles() -> None:
    with pytest.raises(CycleError):
        replace(
            RULES,
            requirements=(RuleRequirement("cycle", RuleStatus.VERIFIED, frozenset({"cycle"})),),
        )


def test_card_dependency_is_checked_before_dealing() -> None:
    card = replace(CATALOG[0], required_rules=frozenset({"unknown-effect"}))
    with pytest.raises(UnsupportedRulesError, match="unknown-effect=unknown"):
        GameEngine(RULES, (card, *CATALOG[1:])).prepare_opening(DECKS, 7)


def test_documented_unknown_boundaries_block_a_match() -> None:
    ledger = Path(__file__).resolve().parents[2] / "docs/rulings/wb-constructed-20261209-r1.csv"
    with ledger.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    requirements = tuple(
        RuleRequirement(
            row["rule_id"], RuleStatus(row["status"]), frozenset(row["depends_on"].split())
        )
        for row in rows
    )
    rules = replace(
        RULES,
        requirements=requirements,
        match_rules=frozenset(row["rule_id"] for row in rows if row["sample_required"] == "yes"),
    )
    engine = GameEngine(rules, CATALOG)
    with pytest.raises(UnsupportedRulesError) as error:
        engine.new_game(DECKS, seed=7)
    assert {key for key, status in error.value.reasons if status == RuleStatus.UNKNOWN} == {
        "R02.90",
        "R02.91",
        "R03.91",
        "R06.90",
        "R07.90",
        "R08.90",
    }
    opening = engine.prepare_opening(DECKS, seed=7)
    assert opening.phase == Phase.OPENING
    assert engine.legal_actions(opening, opening.active) == ()


def test_opening_is_seeded_and_instances_are_isolated() -> None:
    # R02.01.P/N probes exclusive seat assignment; R02.02 covers only the initial deal.
    openings = [ENGINE.prepare_opening(DECKS, seed) for seed in range(8)]
    assert {opening.active for opening in openings} == {0, 1}
    state = openings[7]
    other_match = ENGINE.prepare_opening(DECKS, seed=7)
    assert state == other_match
    assert state.players[0].hand[0] is not other_match.players[0].hand[0]
    instances = [card for player in state.players for card in (*player.hand, *player.deck)]
    assert len({card.instance_id for card in instances}) == 8
    assert all(len(player.hand) == 1 and len(player.deck) == 3 for player in state.players)
    card = state.players[0].hand[0]
    with pytest.raises(FrozenInstanceError):
        setattr(card, "damage", 1)
    assert replace(card, damage=1).damage == 1
    assert other_match.players[0].hand[0].damage == 0


def test_turn_draw_resource_cap_and_overflow() -> None:
    # R03.01–03 and R04.01, parameterized analogues.
    engine = GameEngine(replace(RULES, hand_limit=2), CATALOG)
    first = engine.new_game(DECKS, 7)
    state = first.state
    starting = state.active
    waiting = other_seat(starting)
    assert state.players[starting].resource == 1
    assert len(state.players[starting].hand) == 2
    assert state.players[waiting].resource == 0
    next_turn = engine.apply(state, engine.legal_actions(state, starting)[0])
    assert next_turn.state.active == waiting
    assert next_turn.state.players[starting] is state.players[starting]
    assert len(next_turn.state.players[waiting].hand) == 2

    overflow = engine.apply(next_turn.state, engine.legal_actions(next_turn.state, waiting)[0])
    player = overflow.state.players[starting]
    assert player.hand is state.players[starting].hand
    assert player.discard == state.players[starting].deck[:1]
    assert player.resource == player.resource_max == 2
    assert overflow.events[1].kind == EventKind.DRAW_OVERFLOW
    later = engine.apply(overflow.state, engine.legal_actions(overflow.state, starting)[0])
    capped = engine.apply(later.state, engine.legal_actions(later.state, waiting)[0])
    assert capped.state.players[starting].resource_max == 2
    assert state.players[starting].resource_max == 1


def test_exhaustion_and_concession_have_distinct_terminal_outcomes() -> None:
    # R08.02 and R08.05, generic outcomes under the trial turn policy.
    engine = GameEngine(replace(RULES, opening_hand_size=3), CATALOG)
    state = engine.new_game(DECKS, 7).state
    assert not state.players[state.active].deck and state.outcome is None
    second = engine.apply(state, engine.legal_actions(state, state.active)[0]).state
    exhausted = engine.apply(second, engine.legal_actions(second, second.active)[0]).state
    assert exhausted.outcome is not None
    assert exhausted.outcome.reason == EndReason.EMPTY_DECK
    assert exhausted.outcome.winner == second.active
    assert exhausted.players is second.players
    assert engine.legal_actions(exhausted, second.active) == ()

    concede = engine.legal_actions(state, other_seat(state.active))[0]
    ended = engine.apply(state, concede).state
    assert ended.outcome is not None and ended.outcome.reason == EndReason.CONCESSION
    assert ended.outcome.winner == state.active


def test_illegal_action_preserves_state_and_rng() -> None:
    state = ENGINE.new_game(DECKS, 7).state
    snapshot = ENGINE.new_game(DECKS, 7).state
    invalid = (
        Action(other_seat(state.active), state.decision, ActionKind.END_TURN),
        Action(state.active, state.decision - 1, ActionKind.END_TURN),
    )
    for action in invalid:
        with pytest.raises(IllegalActionError):
            ENGINE.apply(state, action)
        assert state == snapshot
        assert state.rng_state == snapshot.rng_state
    other_engine = GameEngine(replace(RULES, resource_cap=9), CATALOG)
    with pytest.raises(ValueError, match="ルールセットが一致しません"):
        other_engine.observe(state, state.active)


@given(st.integers())
def test_same_initial_conditions_and_action_sequence_replay(seed: int) -> None:
    left = ENGINE.new_game(DECKS, seed)
    right = ENGINE.new_game(DECKS, seed)
    assert left == right
    for _ in range(3):
        action = ENGINE.legal_actions(left.state, left.state.active)[0]
        left = ENGINE.apply(left.state, action)
        right = ENGINE.apply(right.state, action)
        assert left == right


@pytest.mark.parametrize("seat", [0, 1])
@given(hidden_seed=st.integers())
def test_hidden_states_do_not_affect_observation_or_actions(seat: Seat, hidden_seed: int) -> None:
    state = ENGINE.new_game(DECKS, 7).state
    rival = other_seat(seat)
    own = state.players[seat]
    opponent = state.players[rival]
    incoming = next(
        card for card in opponent.deck if card.definition != opponent.hand[0].definition
    )
    changed_hand = (incoming, *opponent.hand[1:])
    changed_deck = tuple(
        opponent.hand[0] if card is incoming else card for card in reversed(opponent.deck)
    )
    changed = replace(
        opponent,
        hand=tuple(replace(card, instance_id=card.instance_id + 100) for card in changed_hand),
        deck=tuple(replace(card, instance_id=card.instance_id + 100) for card in changed_deck),
    )
    own_hidden = replace(own, deck=own.deck[::-1])
    alternate = replace(
        state,
        players=(own_hidden, changed) if seat == 0 else (changed, own_hidden),
        rng_state=cast(RandomState, Random(hidden_seed).getstate()),
    )
    assert alternate != state
    assert ENGINE.observe(state, seat) == ENGINE.observe(alternate, seat)
    before = ENGINE.legal_actions(state, seat)
    after = ENGINE.legal_actions(alternate, seat)
    assert before == after
    assert tuple(action.action_id for action in before) == tuple(
        action.action_id for action in after
    )


def test_draw_event_only_reveals_card_to_its_owner() -> None:
    state = ENGINE.new_game(DECKS, 7).state
    waiting = other_seat(state.active)
    player = state.players[waiting]
    next_card = next(card for card in player.deck if card.definition != player.deck[0].definition)
    changed = replace(
        player, deck=(next_card, *(card for card in player.deck if card != next_card))
    )
    alternate = replace(
        state, players=(changed, state.players[1]) if waiting == 0 else (state.players[0], changed)
    )
    action = ENGINE.legal_actions(state, state.active)[0]
    events = ENGINE.apply(state, action).events
    alternate_events = ENGINE.apply(alternate, action).events
    owner_events = ENGINE.observe_events(events, waiting)
    rival_events = ENGINE.observe_events(events, state.active)
    assert owner_events[-1].card is not None and rival_events[-1].card is None
    assert owner_events != ENGINE.observe_events(alternate_events, waiting)
    assert rival_events == ENGINE.observe_events(alternate_events, state.active)


@pytest.mark.parametrize(
    ("kind", "reason", "winner"),
    [
        (OutcomeKind.SEAT_0_WIN, EndReason.CONCESSION, 0),
        (OutcomeKind.SEAT_1_WIN, EndReason.EMPTY_DECK, 1),
        (OutcomeKind.BOTH_LOSE, EndReason.TURN_LIMIT, None),
        (OutcomeKind.DRAW, EndReason.RULE_RESULT, None),
    ],
)
def test_game_outcome_distinguishes_all_terminal_results(
    kind: OutcomeKind, reason: EndReason, winner: Seat | None
) -> None:
    state = ENGINE.new_game(DECKS, seed=7).state
    assert state.outcome is None and state.simulation_stop is None
    completed = replace(state, phase=Phase.FINISHED, outcome=Outcome(kind, reason))
    view = ENGINE.observe(completed, 0)
    assert view.outcome == Outcome(kind, reason)
    assert view.outcome.winner == winner
    assert view.simulation_stop is None and view.actions == ()


@pytest.mark.parametrize("reason", list(SimulationStop))
def test_simulation_stop_preserves_state_and_has_no_game_result(reason: SimulationStop) -> None:
    state = ENGINE.new_game(DECKS, seed=7).state
    stopped = ENGINE.interrupt(state, reason)
    assert stopped.players is state.players and stopped.rng_state is state.rng_state
    assert state.phase == Phase.TURN and state.simulation_stop is None
    view = ENGINE.observe(stopped, 0)
    assert view.phase == Phase.INTERRUPTED and view.simulation_stop == reason
    assert view.outcome is None and view.actions == ()
    with pytest.raises(IllegalActionError):
        ENGINE.apply(stopped, ENGINE.legal_actions(state, state.active)[0])


def test_mulligan_phase_cannot_skip_into_turn_or_expose_private_selection() -> None:
    opening = ENGINE.prepare_opening(DECKS, seed=7)
    preparing = replace(opening, phase=Phase.PREPARATION)
    initial_choice = begin_mulligan(opening)
    choosing = submit_mulligan(initial_choice, 1, ())
    alternate = submit_mulligan(initial_choice, 1, (0,))
    locked = submit_mulligan(alternate, 0, ())
    assert ENGINE.observe(choosing, 0) == ENGINE.observe(alternate, 0)
    assert ENGINE.legal_actions(choosing, 0) == ENGINE.legal_actions(alternate, 0) == ()
    for state in (preparing, opening, choosing, locked):
        with pytest.raises(IllegalActionError):
            ENGINE.apply(state, Action(state.active, state.decision, ActionKind.END_TURN))
        assert state.rng_state is opening.rng_state
    with pytest.raises(ValueError, match="両席"):
        replace(choosing, phase=Phase.MULLIGAN_LOCKED)

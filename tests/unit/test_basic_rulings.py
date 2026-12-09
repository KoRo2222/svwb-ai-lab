from collections import Counter
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from svwb_ai_lab.engine.components import advance_component_turn, prepare_component_opening
from svwb_ai_lab.engine.model import (
    CardDefinition,
    EndReason,
    EventKind,
    GameState,
    OutcomeKind,
    Phase,
    Seat,
)
from svwb_ai_lab.engine.profiles import official_profile
from svwb_ai_lab.engine.rules import Deck, UnsupportedRulesError, validate_deck
from svwb_ai_lab.engine.transitions import (
    activate_extra_pp,
    begin_mulligan,
    cancel_extra_pp,
    close_turn,
    concede,
    draw_one,
    empty_draw_outcome,
    exchange_mulligan,
    leader_health_outcome,
    other_seat,
    refresh_pp,
    replace_player,
    spend_pp,
    submit_mulligan,
)

RULES = official_profile().ruleset
CATALOG = tuple(
    CardDefinition(f"c{i}", "1", f"試験札{i}", f"c{i}", None, 1, 1, 1) for i in range(14)
)
DECK = Deck("swordcraft", tuple(card.card_id for card in CATALOG for _ in range(3))[:40])


def opening(seed: int = 7) -> GameState:
    return prepare_component_opening(CATALOG, (DECK, DECK), seed)


def turn(first: Seat = 0, actor: Seat = 1, number: int = 5, pp: int = 5) -> GameState:
    state = replace(opening(), first_seat=first, active=actor, phase=Phase.TURN)
    return replace_player(
        state,
        actor,
        replace(state.players[actor], turns_taken=number, resource=pp, resource_max=pp),
    )


@pytest.mark.parametrize("size", [39, 41])
def test_R01_01_deck_size(size: int) -> None:
    assert len(validate_deck(RULES, CATALOG, DECK)) == 40
    ids = (*DECK.card_ids, "c13")[:size]
    with pytest.raises(ValueError, match="40枚が必要"):
        validate_deck(RULES, CATALOG, replace(DECK, card_ids=ids))


def test_R01_02_faction() -> None:
    matching = replace(CATALOG[0], faction="swordcraft")
    assert validate_deck(RULES, (matching, *CATALOG[1:]), DECK)[0] == matching
    with pytest.raises(ValueError, match="編成できない"):
        validate_deck(RULES, (replace(matching, faction="forestcraft"), *CATALOG[1:]), DECK)


def test_R01_03_copy_limit_across_printings() -> None:
    alternate = replace(CATALOG[0], card_id="alternate")
    legal = replace(DECK, card_ids=("alternate", *DECK.card_ids[1:]))
    assert len(validate_deck(RULES, (*CATALOG, alternate), legal)) == 40
    with pytest.raises(ValueError, match="同名上限"):
        validate_deck(
            RULES,
            (*CATALOG, alternate),
            replace(legal, card_ids=(*legal.card_ids[:-1], "alternate")),
        )


def test_R01_04_token() -> None:
    assert all(not card.token for card in validate_deck(RULES, CATALOG, DECK))
    with pytest.raises(ValueError, match="編成できない"):
        validate_deck(RULES, (replace(CATALOG[0], token=True), *CATALOG[1:]), DECK)


def test_R02_01_seeded_deal_and_exclusive_first_seat() -> None:
    assert {opening(seed).first_seat for seed in range(16)} == {0, 1}
    state = opening()
    assert state == opening()
    assert state.phase == Phase.OPENING and state.first_seat == state.active
    assert all(len(player.hand) == 4 and len(player.deck) == 36 for player in state.players)
    assert (
        len({card.instance_id for player in state.players for card in (*player.hand, *player.deck)})
        == 80
    )


@given(st.sets(st.integers(0, 3)))
def test_R02_02_private_lock_and_card_conservation(selected: set[int]) -> None:
    state = begin_mulligan(opening())
    player = state.players[0]
    choice = tuple(sorted(selected))
    one = submit_mulligan(state, 0, choice)
    assert one.mulligan_selections == (choice, None) and one.phase == Phase.MULLIGAN
    with pytest.raises(ValueError, match="確定できません"):
        submit_mulligan(one, 0, ())
    both = submit_mulligan(one, 1, ())
    incoming = tuple(card.instance_id for card in player.deck[: len(choice)])
    exchange = exchange_mulligan(both, 0, incoming)
    assert len(exchange.hand) == 4
    assert Counter((*exchange.hand, *exchange.remaining_deck, *exchange.returned)) == Counter(
        (*player.hand, *player.deck)
    )
    assert state.rng_state is both.rng_state
    assert exchange == exchange_mulligan(both, 0, incoming)


def test_R02_03_only_remaining_instances_can_be_drawn() -> None:
    initial = begin_mulligan(opening())
    player = initial.players[0]
    index, same_name = next(
        (index, candidate)
        for index, card in enumerate(player.hand)
        for candidate in player.deck
        if candidate.definition.name == card.definition.name
    )
    state = submit_mulligan(submit_mulligan(initial, 0, (index,)), 1, ())
    assert exchange_mulligan(state, 0, (same_name.instance_id,)).hand[index] == same_name
    with pytest.raises(ValueError, match="交換前の山札"):
        exchange_mulligan(state, 0, (player.hand[index].instance_id,))


def test_R03_01_and_R03_02_turn_order_and_one_draw() -> None:
    state = turn(first=1, actor=1, number=1, pp=1)
    next_turn = advance_component_turn(state, 1)
    assert next_turn == advance_component_turn(state, 1)
    assert next_turn.state.active == 0
    assert next_turn.state.players[0].turns_taken == 1
    assert len(next_turn.state.players[0].deck) == 35 and len(next_turn.state.players[0].hand) == 5
    assert next_turn.state.players[1] is state.players[1]
    assert next_turn.state.rng_state is state.rng_state
    with pytest.raises(ValueError, match="手番"):
        advance_component_turn(state, 0)
    assert other_seat(1) == 0


def test_R03_03_recovery_cap_and_payment() -> None:
    player = turn().players[1]
    refreshed = refresh_pp(spend_pp(player, 5), 10)
    assert refreshed.resource == refreshed.resource_max == 6
    capped = refresh_pp(replace(player, resource_max=10), 10)
    assert capped.resource == capped.resource_max == 10
    with pytest.raises(ValueError, match="消費PP"):
        spend_pp(refreshed, 7)
    assert refreshed.resource == 6


def test_R03_04_temporary_pp_and_first_seat_rejection() -> None:
    state = turn(number=10, pp=10)
    boosted = activate_extra_pp(state, 1)
    assert boosted.players[1].resource == 11 and boosted.players[1].resource_max == 10
    assert boosted.rng_state is state.rng_state
    with pytest.raises(ValueError, match="使用できません"):
        activate_extra_pp(turn(actor=0), 0)


def test_R03_05_extra_pp_reuse_cutoff() -> None:
    fifth = activate_extra_pp(turn(number=5), 1)
    first = spend_pp(fifth.players[1], 6)
    assert first.extra_pp_first_use == 5 and first.extra_pp_uses == 1
    sixth = replace_player(turn(number=6, pp=6), 1, refresh_pp(first, 10))
    second = spend_pp(activate_extra_pp(sixth, 1).players[1], 7)
    assert second.extra_pp_uses == 2
    first_after_boundary = spend_pp(activate_extra_pp(turn(number=6, pp=6), 1).players[1], 7)
    for spent in (second, first_after_boundary):
        seventh = replace_player(turn(number=7, pp=7), 1, refresh_pp(spent, 10))
        with pytest.raises(ValueError, match="使用できません"):
            activate_extra_pp(seventh, 1)


def test_R03_06_cancellation_and_end_turn() -> None:
    boosted = activate_extra_pp(turn(), 1)
    reserved = replace_player(boosted, 1, spend_pp(boosted.players[1], 5))
    assert reserved.players[1].resource == 1
    assert cancel_extra_pp(reserved, 1).players[1].resource == 0
    closed = close_turn(reserved, 1, 40)
    assert isinstance(closed, type(reserved)) and closed.players[1].resource == 0
    consumed = replace_player(reserved, 1, spend_pp(reserved.players[1], 1))
    with pytest.raises(ValueError, match="取り消せる"):
        cancel_extra_pp(consumed, 1)
    assert consumed.players[1].extra_pp_uses == 1


@pytest.mark.parametrize("size", [8, 9])
def test_R04_01_hand_overflow(size: int) -> None:
    player = opening().players[0]
    stocked = replace(
        player, hand=(*player.hand, *player.deck[: size - 4]), deck=player.deck[size - 4 :]
    )
    drawn, event = draw_one(stocked, 0, RULES.hand_limit)
    assert len(drawn.hand) == 9
    if size == 9:
        assert drawn.hand == stocked.hand and drawn.discard == stocked.deck[:1]
        assert event.kind == EventKind.DRAW_OVERFLOW
    else:
        assert not drawn.discard and event.kind == EventKind.CARD_DRAWN


def test_R08_01_single_leader_death() -> None:
    state = turn()
    assert all(player.health == 20 for player in state.players)
    assert (
        leader_health_outcome(replace_player(state, 0, replace(state.players[0], health=1))) is None
    )
    outcome = leader_health_outcome(replace_player(state, 0, replace(state.players[0], health=0)))
    assert outcome is not None and outcome.winner == 1 and outcome.reason == EndReason.LEADER_HEALTH


def test_R08_02_last_card_and_empty_draw_boundary() -> None:
    state = turn()
    player = replace(state.players[0], deck=state.players[0].deck[:1])
    drawn, _ = draw_one(player, 0, 9)
    assert empty_draw_outcome(player, 0) is None
    outcome = empty_draw_outcome(drawn, 0)
    assert outcome is not None and outcome.reason == EndReason.EMPTY_DECK and outcome.winner == 1
    stopped = replace_player(state, 0, drawn)
    with pytest.raises(UnsupportedRulesError, match=r"R03\.91"):
        advance_component_turn(stopped, 1)
    assert stopped.players[0] is drawn and stopped.rng_state is state.rng_state


def test_R08_04_second_seat_turn_limit() -> None:
    first = turn(first=0, actor=0, number=40, pp=10)
    assert advance_component_turn(first, 0).state.outcome is None
    second = turn(first=0, actor=1, number=40, pp=10)
    ended = advance_component_turn(second, 1).state
    assert ended.outcome is not None and ended.outcome.kind == OutcomeKind.BOTH_LOSE
    assert ended.outcome.reason == EndReason.TURN_LIMIT
    with pytest.raises(ValueError, match="手番"):
        advance_component_turn(ended, 1)


def test_R08_05_concession() -> None:
    state = turn()
    assert advance_component_turn(state, 1).state.outcome is None
    outcome = concede(state, 0).state.outcome
    assert outcome is not None and outcome.reason == EndReason.CONCESSION and outcome.winner == 1

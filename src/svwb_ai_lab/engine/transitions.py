"""個別の裁定を検証できる不変の状態遷移。"""

from dataclasses import dataclass, replace
from random import Random
from typing import TYPE_CHECKING, cast

from .model import (
    CardDefinition,
    CardInstance,
    EndReason,
    Event,
    EventKind,
    GameState,
    Outcome,
    OutcomeKind,
    Phase,
    PlayerState,
    RandomState,
    Seat,
    Transition,
)

if TYPE_CHECKING:
    from .rules import Ruleset


def other_seat(seat: Seat) -> Seat:
    return 1 if seat == 0 else 0


def deal_opening(
    rules: "Ruleset",
    factions: tuple[str, str],
    definitions: tuple[tuple[CardDefinition, ...], tuple[CardDefinition, ...]],
    seed: int,
) -> GameState:
    if type(seed) is not int:
        raise ValueError("シードは整数を指定してください")
    rng = Random(seed)
    first: Seat = 0 if rng.randrange(2) == 0 else 1
    players: list[PlayerState] = []
    for seat in (0, 1):
        cards = [
            CardInstance(seat * rules.deck_size + index, definition, seat, seat)
            for index, definition in enumerate(definitions[seat])
        ]
        rng.shuffle(cards)
        count = rules.opening_hand_size
        players.append(
            PlayerState(
                factions[seat], rules.starting_health, tuple(cards[count:]), tuple(cards[:count])
            )
        )
    return GameState(
        rules,
        (players[0], players[1]),
        first,
        Phase.OPENING,
        0,
        cast(RandomState, rng.getstate()),
        first_seat=first,
    )


def _check_slots(player: PlayerState, slots: tuple[int, ...]) -> None:
    if len(set(slots)) != len(slots) or any(
        type(slot) is not int or not 0 <= slot < len(player.hand) for slot in slots
    ):
        raise ValueError("引き直しに指定した手札位置が無効です")


def begin_mulligan(state: GameState) -> GameState:
    if state.phase != Phase.OPENING:
        raise ValueError("初期手札の配布後に引き直しを開始してください")
    return replace(state, phase=Phase.MULLIGAN)


def submit_mulligan(state: GameState, seat: Seat, slots: tuple[int, ...]) -> GameState:
    if type(seat) is not int or seat not in (0, 1):
        raise ValueError("座席が無効です")
    if state.phase != Phase.MULLIGAN or state.mulligan_selections[seat] is not None:
        raise ValueError("この座席は引き直しを確定できません")
    _check_slots(state.players[seat], slots)
    choices = list(state.mulligan_selections)
    choices[seat] = tuple(sorted(slots))
    phase = Phase.MULLIGAN_LOCKED if None not in choices else Phase.MULLIGAN
    return replace(state, phase=phase, mulligan_selections=(choices[0], choices[1]))


@dataclass(frozen=True, slots=True)
class MulliganExchange:
    hand: tuple[CardInstance, ...]
    remaining_deck: tuple[CardInstance, ...]
    returned: tuple[CardInstance, ...]


def exchange_mulligan(
    state: GameState, seat: Seat, incoming_ids: tuple[int, ...]
) -> MulliganExchange:
    """与えられた交換ドローを適用し、戻す札は山札への挿入前に留める。"""
    if type(seat) is not int or seat not in (0, 1):
        raise ValueError("座席が無効です")
    if state.phase != Phase.MULLIGAN_LOCKED:
        raise ValueError("引き直しには両席の確定が必要です")
    slots = state.mulligan_selections[seat]
    assert slots is not None
    player = state.players[seat]
    _check_slots(player, slots)
    deck = {card.instance_id: card for card in player.deck}
    incoming_set = set(incoming_ids)
    if len(incoming_ids) != len(slots) or len(incoming_set) != len(slots):
        raise ValueError("引き直しの交換枚数が選択枚数と一致しません")
    if not incoming_set <= deck.keys():
        raise ValueError("交換候補には交換前の山札にある個体を指定してください")
    hand = list(player.hand)
    for slot, instance_id in zip(slots, incoming_ids, strict=True):
        hand[slot] = deck[instance_id]
    return MulliganExchange(
        tuple(hand),
        tuple(card for card in player.deck if card.instance_id not in incoming_set),
        tuple(player.hand[slot] for slot in slots),
    )


def refresh_pp(player: PlayerState, cap: int) -> PlayerState:
    maximum = min(player.resource_max + 1, cap)
    return replace(
        player, resource_max=maximum, resource=maximum, turns_taken=player.turns_taken + 1
    )


def spend_pp(player: PlayerState, amount: int) -> PlayerState:
    if type(amount) is not int or not 0 <= amount <= player.resource:
        raise ValueError("消費PPが無効か、残PPが不足しています")
    remaining = player.resource - amount
    if player.extra_pp_active and remaining == 0:
        return replace(
            player,
            resource=remaining,
            extra_pp_active=False,
            extra_pp_first_use=player.extra_pp_first_use or player.turns_taken,
            extra_pp_uses=player.extra_pp_uses + 1,
        )
    return replace(player, resource=remaining)


def _require_active(state: GameState, seat: Seat) -> PlayerState:
    if type(seat) is not int or state.phase != Phase.TURN or seat != state.active:
        raise ValueError("操作できる手番ではありません")
    return state.players[seat]


def replace_player(state: GameState, seat: Seat, player: PlayerState) -> GameState:
    players = (player, state.players[1]) if seat == 0 else (state.players[0], player)
    return replace(state, players=players)


def activate_extra_pp(state: GameState, seat: Seat) -> GameState:
    player = _require_active(state, seat)
    first_use = player.extra_pp_first_use
    reusable = (
        player.extra_pp_uses == 1
        and first_use is not None
        and first_use <= 5
        and player.turns_taken >= 6
    )
    if (
        state.first_seat is None
        or seat == state.first_seat
        or player.extra_pp_active
        or not (player.extra_pp_uses == 0 or reusable)
    ):
        raise ValueError("エクストラPPを使用できません")
    return replace_player(
        state, seat, replace(player, resource=player.resource + 1, extra_pp_active=True)
    )


def cancel_extra_pp(state: GameState, seat: Seat) -> GameState:
    player = _require_active(state, seat)
    if not player.extra_pp_active or player.resource < 1:
        raise ValueError("取り消せるエクストラPPがありません")
    return replace_player(
        state, seat, replace(player, resource=player.resource - 1, extra_pp_active=False)
    )


def draw_one(player: PlayerState, actor: Seat, hand_limit: int) -> tuple[PlayerState, Event]:
    if not player.deck:
        raise ValueError("空の山札は終局判定へ渡してください")
    card, deck = player.deck[0], player.deck[1:]
    if len(player.hand) < hand_limit:
        return replace(player, deck=deck, hand=(*player.hand, card)), Event(
            EventKind.CARD_DRAWN, actor, card
        )
    return replace(player, deck=deck, discard=(*player.discard, card)), Event(
        EventKind.DRAW_OVERFLOW, actor
    )


def begin_nonempty_turn(state: GameState, actor: Seat) -> Transition:
    if state.phase != Phase.TURN:
        raise ValueError("ターン開始には手番へ進める状態が必要です")
    player, draw_event = draw_one(
        refresh_pp(state.players[actor], state.ruleset.resource_cap),
        actor,
        state.ruleset.hand_limit,
    )
    updated = replace_player(state, actor, player)
    return Transition(
        replace(updated, active=actor, phase=Phase.TURN, decision=state.decision + 1),
        (Event(EventKind.TURN_STARTED, actor), draw_event),
    )


def finish(state: GameState, outcome: Outcome, seat: Seat) -> Transition:
    if state.phase != Phase.TURN:
        raise ValueError("対戦が進行中ではありません")
    return Transition(
        replace(state, phase=Phase.FINISHED, decision=state.decision + 1, outcome=outcome),
        (Event(EventKind.FINISHED, seat),),
    )


def loss_outcome(loser: Seat, reason: EndReason) -> Outcome:
    return Outcome(OutcomeKind.SEAT_1_WIN if loser == 0 else OutcomeKind.SEAT_0_WIN, reason)


def concede(state: GameState, seat: Seat) -> Transition:
    if type(seat) is not int or seat not in (0, 1):
        raise ValueError("座席が無効です")
    return finish(state, loss_outcome(seat, EndReason.CONCESSION), seat)


def leader_health_outcome(state: GameState) -> Outcome | None:
    seats: tuple[Seat, Seat] = (0, 1)
    defeated = tuple(seat for seat in seats if state.players[seat].health <= 0)
    if len(defeated) == 2:
        raise ValueError("両リーダーの体力が0になる処理は個別裁定が必要です")
    if defeated:
        return loss_outcome(defeated[0], EndReason.LEADER_HEALTH)
    return None


def empty_draw_outcome(player: PlayerState, seat: Seat) -> Outcome | None:
    return loss_outcome(seat, EndReason.EMPTY_DECK) if not player.deck else None


def close_turn(state: GameState, actor: Seat, turn_limit: int | None) -> Transition | GameState:
    player = _require_active(state, actor)
    if player.extra_pp_active:
        state = cancel_extra_pp(state, actor)
    if turn_limit is not None and state.first_seat != actor and player.turns_taken == turn_limit:
        if state.first_seat is None:
            raise ValueError("先後が確定していません")
        return finish(state, Outcome(OutcomeKind.BOTH_LOSE, EndReason.TURN_LIMIT), actor)
    return state

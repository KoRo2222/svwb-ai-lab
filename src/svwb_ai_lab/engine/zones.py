"""生成・変身用の個体割当と直接召喚の解決。"""

from dataclasses import replace
from random import Random
from typing import cast

from .errors import BattleUnsupportedError
from .model import (
    CardDefinition,
    CardInstance,
    Event,
    EventKind,
    GameState,
    Phase,
    RandomState,
    Seat,
)
from .transitions import replace_player


def create_instance(
    state: GameState, definition: CardDefinition, owner: Seat, controller: Seat
) -> tuple[GameState, CardInstance]:
    number = state.next_instance_id
    if number is None:
        # 盤面を直接組み立てる検証経路でも既存個体と重複させない。
        number = 1 + max(
            (
                card.instance_id
                for player in state.players
                for zone in (
                    player.hand,
                    player.deck,
                    player.board,
                    player.discard,
                    player.banished,
                )
                for card in zone
            ),
            default=-1,
        )
    instance = CardInstance(
        number, definition, owner, controller, entered_turn=state.players[controller].turns_taken
    )
    return replace(state, next_instance_id=number + 1), instance


def resolve_direct_summon(
    state: GameState, seat: Seat, field_limit: int
) -> tuple[GameState, tuple[Event, ...]]:
    """発動時点を指定した個別検証盤面で、デッキの個体を場へ移動する。"""
    if (
        type(seat) is not int
        or type(field_limit) is not int
        or state.phase != Phase.TURN
        or state.active != seat
        or field_limit <= 0
    ):
        raise ValueError("手番側の直接召喚の発動時点と正の場の上限が必要です")
    player = state.players[seat]
    if player.turns_taken <= 0 or player.direct_summon_checked_turn == player.turns_taken:
        raise ValueError("この自ターンの直接召喚を解決できるのは発動時点の1回だけです")
    player = replace(player, direct_summon_checked_turn=player.turns_taken)
    available = field_limit - len(player.board)
    if available <= 0:
        return replace_player(state, seat, player), ()
    by_name: dict[str, list[CardInstance]] = {}
    for card in player.deck:
        if card.definition.direct_summon_turn == player.turns_taken:
            if card.owner != seat or card.controller != seat:
                raise BattleUnsupportedError("R15.91", "支配権が移動したカードの直接召喚")
            by_name.setdefault(card.definition.copy_group, []).append(card)
    if not by_name:
        return replace_player(state, seat, player), ()
    if len(by_name) > available:
        raise BattleUnsupportedError("R15.91", "同時に条件を満たした名前の数が空き枠を超える")
    state.ruleset.require(
        frozenset(
            rule
            for group in by_name.values()
            for card in group
            for rule in card.definition.required_rules
        )
    )
    rng = Random(0)
    rng.setstate(state.rng_state)
    selected = [
        replace(group[0] if len(group) == 1 else rng.choice(group), entered_turn=player.turns_taken)
        for group in by_name.values()
    ]
    if len(selected) > 1:
        rng.shuffle(selected)
    ids = {card.instance_id for card in selected}
    player = replace(
        player,
        board=(*player.board, *selected),
        deck=tuple(card for card in player.deck if card.instance_id not in ids),
    )
    result = replace_player(state, seat, player)
    return replace(
        result, rng_state=cast(RandomState, rng.getstate()), decision=state.decision + 1
    ), tuple(Event(EventKind.DIRECT_SUMMONED, seat, public_card=card) for card in selected)

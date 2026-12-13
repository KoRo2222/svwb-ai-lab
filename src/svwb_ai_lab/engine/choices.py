"""公開盤面を使った選択肢の生成と照合。"""

from itertools import combinations

from .model import Action, ActionKind, CardKind, GameState, Keyword, Seat, Selection, Target
from .transitions import other_seat


def enemy_followers(state: GameState, actor: Seat, *, chosen: bool) -> tuple[Target, ...]:
    rival = other_seat(actor)
    return tuple(
        Target(rival, slot)
        for slot, card in enumerate(state.players[rival].board)
        if card.definition.kind == CardKind.FOLLOWER
        and (not chosen or (Keyword.AURA not in card.definition.keywords and not card.has_stealth))
    )


def target_sets(
    candidates: tuple[Target, ...], minimum: int, maximum: int
) -> tuple[tuple[Target, ...], ...]:
    # この対象集合は順序を持たない。カード個体IDは列挙に用いない。
    return tuple(
        group
        for count in range(minimum, min(maximum, len(candidates)) + 1)
        for group in combinations(candidates, count)
    )


def selectable(
    state: GameState, actor: Seat, selection: Selection
) -> tuple[tuple[Target, ...], ...]:
    return target_sets(
        enemy_followers(state, actor, chosen=True), selection.minimum, selection.maximum
    )


def choice_actions(state: GameState, actor: Seat) -> tuple[Action, ...]:
    continuation = state.continuation
    if continuation is None or actor != continuation.actor:
        return ()
    selection = continuation.ability.ability.effects[continuation.effect_index].selection
    assert selection is not None
    return tuple(
        Action(
            actor, state.decision, ActionKind.SELECT, targets=targets, choice_step=continuation.step
        )
        for targets in selectable(continuation.staged, actor, selection)
    )


def action_targets_are_valid(action: Action) -> bool:
    if type(action.targets) is not tuple or (action.target is not None and action.targets):
        return False
    targets = (action.target,) if action.target is not None else action.targets
    return all(
        isinstance(target, Target)
        and type(target.seat) is int
        and target.seat in (0, 1)
        and (target.slot is None or (type(target.slot) is int and target.slot >= 0))
        for target in targets
    )


def instance_ids(state: GameState, targets: tuple[Target, ...]) -> tuple[int, ...]:
    return tuple(
        state.players[target.seat].board[target.slot].instance_id
        for target in targets
        if target.slot is not None
    )

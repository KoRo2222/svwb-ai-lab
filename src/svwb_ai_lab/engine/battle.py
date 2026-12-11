"""共有のカード使用・戦闘・手動進化。"""

from dataclasses import dataclass, replace

from .effects import BattleUnsupportedError, Resolution, abilities, turn_abilities
from .model import (
    Action,
    ActionKind,
    CardKind,
    Event,
    EventKind,
    Evolution,
    GameState,
    Keyword,
    Phase,
    Seat,
    Target,
    Transition,
    Trigger,
)
from .transitions import other_seat, replace_player, spend_pp


@dataclass(frozen=True, slots=True)
class BattleRules:
    field_limit: int
    initial_ep: int
    initial_sep: int
    evolve_turns: tuple[int, int]
    super_evolve_turns: tuple[int, int]

    def __post_init__(self) -> None:
        if self.field_limit <= 0 or min(self.initial_ep, self.initial_sep) < 0:
            raise ValueError("場の上限または初期進化ポイントが無効です")
        if min(*self.evolve_turns, *self.super_evolve_turns) <= 0:
            raise ValueError("進化の解禁ターンは1以上で指定してください")


def assign_evolution_points(state: GameState, rules: BattleRules) -> GameState:
    return replace(
        state,
        players=(
            replace(state.players[0], ep=rules.initial_ep, sep=rules.initial_sep),
            replace(state.players[1], ep=rules.initial_ep, sep=rules.initial_sep),
        ),
    )


def _chosen_targets(state: GameState, rival: Seat) -> tuple[Target, ...]:
    return tuple(
        Target(rival, index)
        for index, card in enumerate(state.players[rival].board)
        if card.definition.kind == CardKind.FOLLOWER
        and Keyword.AURA not in card.definition.keywords
    )


def play_actions(state: GameState, rules: BattleRules, actor: Seat) -> tuple[Action, ...]:
    player = state.players[actor]
    result: list[Action] = []
    for index, card in enumerate(player.hand):
        definition = card.definition
        if definition.cost > player.resource or (
            definition.kind != CardKind.SPELL and len(player.board) >= rules.field_limit
        ):
            continue
        trigger = Trigger.SPELL if definition.kind == CardKind.SPELL else Trigger.FANFARE
        targeted = any(item.ability.needs_target for item in abilities(card, (trigger,)))
        targets: tuple[Target | None, ...] = (None,)
        if targeted:
            candidates = _chosen_targets(state, other_seat(actor))
            targets = candidates if candidates or definition.kind == CardKind.SPELL else (None,)
        result.extend(
            Action(actor, state.decision, ActionKind.PLAY, index, target) for target in targets
        )
    return tuple(result)


def attack_actions(state: GameState, actor: Seat) -> tuple[Action, ...]:
    player = state.players[actor]
    rival = other_seat(actor)
    defenders = tuple(
        (index, card)
        for index, card in enumerate(state.players[rival].board)
        if card.definition.kind == CardKind.FOLLOWER
    )
    wards = tuple(
        (index, card) for index, card in defenders if Keyword.WARD in card.definition.keywords
    )
    result: list[Action] = []
    for index, card in enumerate(player.board):
        if card.definition.kind != CardKind.FOLLOWER or card.attacked_turn == player.turns_taken:
            continue
        keywords = card.definition.keywords
        can_hit_leader = card.entered_turn != player.turns_taken or Keyword.STORM in keywords
        can_hit_follower = (
            can_hit_leader or card.evolution != Evolution.BASE or Keyword.RUSH in keywords
        )
        if can_hit_follower:
            result.extend(
                Action(actor, state.decision, ActionKind.ATTACK, index, Target(rival, target))
                for target, _ in (wards or defenders)
            )
        if can_hit_leader and not wards:
            result.append(Action(actor, state.decision, ActionKind.ATTACK, index, Target(rival)))
    return tuple(result)


def _available_evolutions(
    state: GameState, rules: BattleRules, actor: Seat
) -> tuple[ActionKind, ...]:
    player = state.players[actor]
    if state.first_seat is None or player.evolved_turn == player.turns_taken:
        return ()
    order = 0 if actor == state.first_seat else 1
    options = []
    if player.ep > 0 and player.turns_taken >= rules.evolve_turns[order]:
        options.append(ActionKind.EVOLVE)
    if player.sep > 0 and player.turns_taken >= rules.super_evolve_turns[order]:
        options.append(ActionKind.SUPER_EVOLVE)
    return tuple(options)


def evolution_actions(state: GameState, rules: BattleRules, actor: Seat) -> tuple[Action, ...]:
    player = state.players[actor]
    options = _available_evolutions(state, rules, actor)
    return tuple(
        Action(actor, state.decision, kind, index)
        for index, card in enumerate(player.board)
        if card.definition.kind == CardKind.FOLLOWER
        and card.evolution == Evolution.BASE
        and card.attacked_turn != player.turns_taken
        for kind in options
    )


def legal_battle_actions(state: GameState, rules: BattleRules, actor: Seat) -> tuple[Action, ...]:
    if state.phase != Phase.TURN or actor != state.active:
        return ()
    return (
        *play_actions(state, rules, actor),
        *attack_actions(state, actor),
        *evolution_actions(state, rules, actor),
    )


def _play(state: GameState, action: Action) -> Transition:
    assert action.source is not None
    actor = action.actor
    player = state.players[actor]
    card = player.hand[action.source]
    hand = (*player.hand[: action.source], *player.hand[action.source + 1 :])
    paid = replace(spend_pp(player, card.definition.cost), hand=hand)
    if card.definition.kind == CardKind.SPELL:
        paid = replace(paid, discard=(*paid.discard, card))
        trigger = Trigger.SPELL
    else:
        card = replace(card, entered_turn=player.turns_taken)
        paid = replace(paid, board=(*paid.board, card))
        trigger = Trigger.FANFARE
    target_id = (
        state.players[action.target.seat].board[action.target.slot].instance_id
        if action.target is not None and action.target.slot is not None
        else None
    )
    resolution = Resolution(
        replace_player(state, actor, paid),
        [Event(EventKind.CARD_PLAYED, actor, public_card=card, target=action.target)],
        abilities(card, (trigger,), target_id),
    )
    return resolution.commit(actor)


def _attack(state: GameState, action: Action) -> Transition:
    assert action.source is not None and action.target is not None
    actor, rival = action.actor, action.target.seat
    player = state.players[actor]
    attacker = player.board[action.source]
    target = action.target.slot
    resolution = Resolution(
        state, [Event(EventKind.ATTACKED, actor, public_card=attacker, target=action.target)]
    )
    resolution.update_card(
        actor, action.source, replace(attacker, attacked_turn=player.turns_taken)
    )
    if target is None:
        resolution.damage_leader(actor, rival, attacker.attack)
        damage = attacker.attack
        target_health = state.players[rival].health
    else:
        defender = state.players[rival].board[target]
        target_health = defender.health
        damage = resolution.damage_follower(actor, rival, target, attacker.attack)
        resolution.damage_follower(rival, actor, action.source, defender.attack)
        forced = frozenset(
            victim.instance_id
            for source, victim in ((attacker, defender), (defender, attacker))
            if Keyword.BANE in source.definition.keywords
        )
        resolution.destroy_followers(forced)
        destroyed = all(
            card.instance_id != defender.instance_id
            for card in resolution.state.players[rival].board
        )
        if attacker.evolution == Evolution.SUPER and destroyed:
            if resolution.state.players[rival].health <= 1 or resolution.pending:
                raise BattleUnsupportedError(
                    "R08.90", "超進化の追加ダメージ・破壊時能力・終局の順序"
                )
            resolution.damage_leader(actor, rival, 1)
    if Keyword.DRAIN in attacker.definition.keywords and damage:
        if damage > target_health:
            raise BattleUnsupportedError("R09.90", "残り体力を上回るダメージでの回復量")
        resolution.heal(actor, damage)
    return resolution.commit(actor)


def _evolve(state: GameState, action: Action) -> Transition:
    assert action.source is not None
    actor = action.actor
    player = state.players[actor]
    super_evolve = action.kind == ActionKind.SUPER_EVOLVE
    card = replace(
        player.board[action.source],
        evolution=Evolution.SUPER if super_evolve else Evolution.EVOLVED,
    )
    paid = replace(
        player,
        ep=player.ep - int(not super_evolve),
        sep=player.sep - int(super_evolve),
        evolved_turn=player.turns_taken,
    )
    kind = EventKind.SUPER_EVOLVED if super_evolve else EventKind.EVOLVED
    triggers = (Trigger.EVOLVE, Trigger.SUPER_EVOLVE) if super_evolve else (Trigger.EVOLVE,)
    resolution = Resolution(
        replace_player(state, actor, paid),
        [Event(kind, actor, public_card=card)],
        abilities(card, triggers),
    )
    resolution.update_card(actor, action.source, card)
    return resolution.commit(actor)


def apply_battle_action(state: GameState, rules: BattleRules, action: Action) -> Transition:
    # 候補と適用の両方で同じ列挙を使い、古い位置指定を実行させない。
    if action.target is not None and (
        type(action.target.seat) is not int
        or (action.target.slot is not None and type(action.target.slot) is not int)
    ):
        raise ValueError("対象の位置が無効です")
    if not isinstance(action.kind, ActionKind):
        raise ValueError("行動の種別が無効です")
    if type(action.source) is not int or action not in legal_battle_actions(
        state, rules, action.actor
    ):
        if (
            type(action.actor) is int
            and action.actor in (0, 1)
            and action.actor == state.active
            and state.phase == Phase.TURN
            and action.decision == state.decision
            and action.target is None
            and action.kind in _available_evolutions(state, rules, action.actor)
            and type(action.source) is int
            and 0 <= action.source < len(state.players[action.actor].board)
        ):
            player = state.players[action.actor]
            card = player.board[action.source]
            if card.definition.kind == CardKind.FOLLOWER:
                if action.kind == ActionKind.SUPER_EVOLVE and card.evolution == Evolution.EVOLVED:
                    raise BattleUnsupportedError("R07.90", "進化済み個体の手動超進化")
                if card.attacked_turn == player.turns_taken:
                    raise BattleUnsupportedError("R06.90", "攻撃したターン中の手動進化")
        raise ValueError("現在の決定ではこの行動を選べません")
    if action.kind == ActionKind.PLAY:
        return _play(state, action)
    if action.kind == ActionKind.ATTACK:
        return _attack(state, action)
    return _evolve(state, action)


def resolve_turn_abilities(state: GameState, trigger: Trigger) -> Transition | None:
    if state.phase != Phase.TURN or trigger not in (Trigger.TURN_END, Trigger.TURN_START):
        raise ValueError("ターン開始時・終了時能力を確認できる状態が必要です")
    pending = turn_abilities(state, state.active, trigger)
    if not pending:
        return None
    return Resolution(state, pending=pending).commit(state.active)

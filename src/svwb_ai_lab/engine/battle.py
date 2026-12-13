"""共有のカード使用・戦闘・手動進化。"""

from dataclasses import dataclass, replace

from .choices import action_targets_are_valid, enemy_followers, instance_ids, target_sets
from .effects import BattleUnsupportedError, Resolution, abilities, turn_abilities
from .model import (
    Action,
    ActionKind,
    BlockedAction,
    CardInstance,
    CardKind,
    Effect,
    EffectKind,
    EffectTarget,
    Event,
    EventKind,
    Evolution,
    GameState,
    Keyword,
    PendingAbility,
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


def _play_options(
    state: GameState, rules: BattleRules, actor: Seat
) -> tuple[tuple[Action, ...], tuple[BlockedAction, ...]]:
    player = state.players[actor]
    result: list[Action] = []
    blocked: list[BlockedAction] = []
    for index, card in enumerate(player.hand):
        definition = card.definition
        if definition.cost > player.resource or (
            definition.kind != CardKind.SPELL and len(player.board) >= rules.field_limit
        ):
            continue
        trigger = Trigger.SPELL if definition.kind == CardKind.SPELL else Trigger.FANFARE
        targeted = tuple(
            item.ability.target_count
            for item in abilities(card, (trigger,))
            if item.ability.needs_target
        )
        if not targeted:
            result.append(Action(actor, state.decision, ActionKind.PLAY, index))
            continue
        if len(targeted) > 1:
            blocked.append(
                BlockedAction(Action(actor, state.decision, ActionKind.PLAY, index), "R05.90")
            )
            continue
        candidates = enemy_followers(state, actor, chosen=True)
        count = targeted[0]
        if trigger == Trigger.FANFARE:
            count = min(count, len(candidates))
        for group in target_sets(candidates, count, count):
            if len(group) == 1:
                result.append(Action(actor, state.decision, ActionKind.PLAY, index, group[0]))
            else:
                result.append(Action(actor, state.decision, ActionKind.PLAY, index, targets=group))
    return tuple(result), tuple(blocked)


def play_actions(state: GameState, rules: BattleRules, actor: Seat) -> tuple[Action, ...]:
    return _play_options(state, rules, actor)[0]


def _attack_options(
    state: GameState, actor: Seat
) -> tuple[tuple[Action, ...], tuple[BlockedAction, ...]]:
    player = state.players[actor]
    rival = other_seat(actor)
    defenders = tuple(
        (index, card)
        for index, card in enumerate(state.players[rival].board)
        if card.definition.kind == CardKind.FOLLOWER
        and Keyword.INTIMIDATE not in card.definition.keywords
        and not card.has_stealth
    )
    wards = tuple(
        (index, card) for index, card in defenders if Keyword.WARD in card.definition.keywords
    )
    result: list[Action] = []
    blocked: list[BlockedAction] = []
    for index, card in enumerate(player.board):
        if card.definition.kind != CardKind.FOLLOWER or card.attacked_turn == player.turns_taken:
            continue
        keywords = card.definition.keywords
        can_hit_leader = card.entered_turn != player.turns_taken or Keyword.STORM in keywords
        can_hit_follower = (
            can_hit_leader or card.evolution != Evolution.BASE or Keyword.RUSH in keywords
        )
        if can_hit_follower:
            attacks = (
                Action(actor, state.decision, ActionKind.ATTACK, index, Target(rival, target))
                for target, _ in (wards or defenders)
            )
            if card.transformed_turn == player.turns_taken and card.evolution != Evolution.BASE:
                blocked.extend(BlockedAction(attack, "R15.90") for attack in attacks)
            else:
                result.extend(attacks)
        if can_hit_leader and not wards:
            result.append(Action(actor, state.decision, ActionKind.ATTACK, index, Target(rival)))
    return tuple(result), tuple(blocked)


def attack_actions(state: GameState, actor: Seat) -> tuple[Action, ...]:
    return _attack_options(state, actor)[0]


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


def blocked_evolutions(
    state: GameState, rules: BattleRules, actor: Seat
) -> tuple[BlockedAction, ...]:
    if state.phase != Phase.TURN or actor != state.active:
        return ()
    player = state.players[actor]
    blocked: list[BlockedAction] = []
    for index, card in enumerate(player.board):
        if card.definition.kind != CardKind.FOLLOWER:
            continue
        for kind in _available_evolutions(state, rules, actor):
            action = Action(actor, state.decision, kind, index)
            if card.evolution == Evolution.EVOLVED and kind == ActionKind.SUPER_EVOLVE:
                blocked.append(BlockedAction(action, "R07.90"))
            elif card.evolution == Evolution.BASE and card.attacked_turn == player.turns_taken:
                blocked.append(BlockedAction(action, "R06.90"))
    return tuple(blocked)


def legal_battle_actions(state: GameState, rules: BattleRules, actor: Seat) -> tuple[Action, ...]:
    if state.phase != Phase.TURN or actor != state.active:
        return ()
    return (
        *play_actions(state, rules, actor),
        *attack_actions(state, actor),
        *evolution_actions(state, rules, actor),
    )


def blocked_battle_actions(
    state: GameState, rules: BattleRules, actor: Seat
) -> tuple[BlockedAction, ...]:
    if state.phase != Phase.TURN or actor != state.active:
        return ()
    return (
        *_play_options(state, rules, actor)[1],
        *_attack_options(state, actor)[1],
        *blocked_evolutions(state, rules, actor),
    )


def _play(state: GameState, rules: BattleRules, action: Action) -> Transition:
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
    targets = (action.target,) if action.target is not None else action.targets
    group = abilities(card, (trigger,), instance_ids(state, targets))
    resolution = Resolution(
        replace_player(state, actor, paid),
        [Event(EventKind.CARD_PLAYED, actor, public_card=card, target=action.target)],
        field_limit=rules.field_limit,
    )
    resolution.enqueue(group)
    return resolution.commit(actor, state)


def _super_attack_damage(
    resolution: Resolution, actor: Seat, rival: Seat, evolution: Evolution
) -> None:
    if evolution != Evolution.SUPER:
        return
    player = resolution.state.players[rival]
    if (player.health <= 1 and not player.barrier) or resolution.pending:
        raise BattleUnsupportedError("R08.90", "超進化の追加ダメージ・破壊時能力・終局の順序")
    resolution.damage_leader(actor, rival, 1)


def _attack_windows(
    attacker: CardInstance, defender: CardInstance | None
) -> tuple[tuple[PendingAbility, ...], ...]:
    if defender is None:
        attacking = abilities(attacker, (Trigger.ATTACK,))
        return (attacking,) if attacking else ()
    attacking = abilities(attacker, (Trigger.ATTACK, Trigger.CLASH), (defender.instance_id,))
    defending = abilities(defender, (Trigger.CLASH,), (attacker.instance_id,))
    if len(attacking) == len(defending) == 1:
        first, second = attacking[0].ability, defending[0].ability
        if (
            first.trigger == Trigger.ATTACK
            and first.effects
            == (Effect(EffectKind.GRANT_BARRIER, 1, EffectTarget.SOURCE_FOLLOWER),)
            and len(second.effects) == 1
            and second.effects[0].kind == EffectKind.DAMAGE
            and second.effects[0].target == EffectTarget.ATTACK_OPPONENT
        ):
            # 公式FAQで順序が確認できるバリア付与と交戦時ダメージの組み合わせ。
            return attacking, defending
    group = (*attacking, *defending)
    return (group,) if group else ()


def _attack(state: GameState, rules: BattleRules, action: Action) -> Transition:
    assert action.source is not None and action.target is not None
    actor, rival = action.actor, action.target.seat
    player = state.players[actor]
    attacker = player.board[action.source]
    target = action.target.slot
    resolution = Resolution(
        state,
        [Event(EventKind.ATTACKED, actor, public_card=attacker, target=action.target)],
        field_limit=rules.field_limit,
    )
    resolution.update_card(
        actor,
        action.source,
        replace(
            attacker,
            attacked_turn=player.turns_taken,
            stealth_lost=attacker.stealth_lost or attacker.has_stealth,
        ),
    )
    defender = state.players[rival].board[target] if target is not None else None
    windows = _attack_windows(attacker, defender)
    for group in windows:
        resolution.enqueue(group)
    trigger_owner = resolution.pending[0][0].source.controller if resolution.pending else None
    super_defender = (
        defender.instance_id
        if defender is not None and attacker.evolution == Evolution.SUPER
        else None
    )
    if resolution.resolve(window_limit=len(windows), super_defender=super_defender) is not None:
        raise BattleUnsupportedError("R05.90", "攻撃・交戦時能力の途中の追加選択")
    if resolution.simultaneous_lethal:
        return resolution.commit(actor)
    if resolution.forced_outcome is not None:
        raise BattleUnsupportedError("R16.90", "攻撃中の空ドローと残りの攻撃処理の順序")
    if any(player.health <= 0 for player in resolution.state.players):
        raise BattleUnsupportedError("R16.90", "交戦前の致死と残りの攻撃処理の順序")
    attacker_slots = {
        card.instance_id: index for index, card in enumerate(resolution.state.players[actor].board)
    }
    if attacker.instance_id not in attacker_slots:
        raise BattleUnsupportedError("R06.91", "相互ダメージ前に攻撃側が場を離れた場合")
    attacker_slot = attacker_slots[attacker.instance_id]
    if defender is not None:
        defender_slots = {
            card.instance_id: index
            for index, card in enumerate(resolution.state.players[rival].board)
        }
        if defender.instance_id not in defender_slots:
            if not any(
                card.instance_id == defender.instance_id
                for card in resolution.state.players[rival].discard
            ):
                raise BattleUnsupportedError("R06.91", "相手が破壊以外で交戦前に場を離れた場合")
            if trigger_owner != actor:
                raise BattleUnsupportedError("R06.91", "相手の能力で交戦相手が破壊された場合")
            _super_attack_damage(resolution, actor, rival, attacker.evolution)
            return resolution.commit(actor, state)
        target = defender_slots[defender.instance_id]
    if resolution.pending:
        raise BattleUnsupportedError("R16.90", "攻撃時に新規誘発した能力と交戦ダメージの順序")
    if target is None:
        target_health = resolution.state.players[rival].health
        damage = resolution.damage_leader(actor, rival, attacker.attack)
    else:
        defender = resolution.state.players[rival].board[target]
        target_health = defender.health
        damage = resolution.damage_follower(actor, rival, target, attacker.attack)
        resolution.damage_follower(rival, actor, attacker_slot, defender.attack)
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
        if destroyed:
            _super_attack_damage(resolution, actor, rival, attacker.evolution)
    if Keyword.DRAIN in attacker.definition.keywords and damage:
        if damage > target_health:
            raise BattleUnsupportedError("R09.90", "残り体力を上回るダメージでの回復量")
        resolution.heal(actor, damage)
    return resolution.commit(actor, state)


def _evolve(state: GameState, rules: BattleRules, action: Action) -> Transition:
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
        field_limit=rules.field_limit,
    )
    resolution.enqueue(abilities(card, triggers))
    resolution.update_card(actor, action.source, card)
    return resolution.commit(actor, state)


def apply_battle_action(state: GameState, rules: BattleRules, action: Action) -> Transition:
    # 候補と適用の両方で同じ列挙を使い、古い位置指定を実行させない。
    if not action_targets_are_valid(action):
        raise ValueError("対象の位置が無効です")
    if not isinstance(action.kind, ActionKind):
        raise ValueError("行動の種別が無効です")
    if type(action.source) is not int or action not in legal_battle_actions(
        state, rules, action.actor
    ):
        if type(action.source) is int:
            for blocked in blocked_battle_actions(state, rules, action.actor):
                if blocked.action == action:
                    details = {
                        "R05.90": "複数の使用時能力が個別に対象を選ぶ順序",
                        "R06.90": "攻撃後の進化・超進化の可否と、進化後の攻撃権",
                        "R07.90": "進化済み個体の手動超進化",
                        "R15.90": "変身したターンに進化した個体の攻撃権",
                    }
                    detail = details[blocked.rule_id]
                    raise BattleUnsupportedError(blocked.rule_id, detail)
        raise ValueError("現在の決定ではこの行動を選べません")
    if action.kind == ActionKind.PLAY:
        return _play(state, rules, action)
    if action.kind == ActionKind.ATTACK:
        return _attack(state, rules, action)
    return _evolve(state, rules, action)


def resolve_turn_abilities(
    state: GameState, trigger: Trigger, field_limit: int | None = None
) -> Transition | None:
    if state.phase != Phase.TURN or trigger not in (Trigger.TURN_END, Trigger.TURN_START):
        raise ValueError("ターン開始時・終了時能力を確認できる状態が必要です")
    pending = turn_abilities(state, state.active, trigger)
    if not pending:
        return None
    resolution = Resolution(state, field_limit=field_limit)
    resolution.enqueue(pending)
    return resolution.commit(state.active)

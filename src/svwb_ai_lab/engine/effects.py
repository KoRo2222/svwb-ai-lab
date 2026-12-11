"""効果の逐次処理と誘発の待機。暫定状態は行動単位で確定する。"""

from dataclasses import dataclass, field, replace

from .model import (
    Ability,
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
    Seat,
    Target,
    Transition,
    Trigger,
)
from .transitions import draw_one, finish, leader_health_outcome, other_seat, replace_player


class BattleUnsupportedError(ValueError):
    def __init__(self, rule_id: str, detail: str) -> None:
        self.rule_id = rule_id
        super().__init__(f"{rule_id} の分岐は未対応です（{detail}）")


@dataclass(frozen=True, slots=True)
class PendingAbility:
    source: CardInstance
    ability: Ability
    target_id: int | None = None


def abilities(
    source: CardInstance, triggers: tuple[Trigger, ...], target_id: int | None = None
) -> list[PendingAbility]:
    return [
        PendingAbility(source, ability, target_id)
        for ability in source.definition.abilities
        if ability.trigger in triggers
    ]


def turn_abilities(state: GameState, seat: Seat, trigger: Trigger) -> list[PendingAbility]:
    return [item for card in state.players[seat].board for item in abilities(card, (trigger,))]


@dataclass(slots=True)
class Resolution:
    state: GameState
    events: list[Event] = field(default_factory=list)
    pending: list[PendingAbility] = field(default_factory=list)

    def update_card(self, seat: Seat, slot: int, card: CardInstance) -> None:
        player = self.state.players[seat]
        board = (*player.board[:slot], card, *player.board[slot + 1 :])
        self.state = replace_player(self.state, seat, replace(player, board=board))

    def heal(self, seat: Seat, amount: int) -> None:
        player = self.state.players[seat]
        restored = min(amount, max(0, self.state.ruleset.starting_health - player.health))
        self.state = replace_player(
            self.state, seat, replace(player, health=player.health + restored)
        )
        self.events.append(Event(EventKind.HEALED, seat, amount=restored, target=Target(seat)))

    def damage_leader(self, source: Seat, target: Seat, amount: int) -> None:
        player = self.state.players[target]
        self.state = replace_player(
            self.state, target, replace(player, health=player.health - amount)
        )
        self.events.append(Event(EventKind.DAMAGE, source, amount=amount, target=Target(target)))

    def damage_follower(self, source: Seat, target: Seat, slot: int, amount: int) -> int:
        card = self.state.players[target].board[slot]
        shielding = Keyword.BARRIER in card.definition.keywords and not card.barrier_used
        immune = card.evolution == Evolution.SUPER and card.controller == self.state.active
        if shielding and (amount == 0 or immune):
            raise BattleUnsupportedError("R16.90", "バリアと0ダメージ・超進化の適用順")
        used_barrier = shielding and amount > 0
        actual = 0 if immune or used_barrier else amount
        self.update_card(
            target,
            slot,
            replace(
                card, damage=card.damage + actual, barrier_used=card.barrier_used or used_barrier
            ),
        )
        self.events.append(
            Event(
                EventKind.DAMAGE,
                source,
                public_card=card,
                amount=actual,
                target=Target(target, slot),
            )
        )
        return actual

    def destroy_followers(self, forced: frozenset[int] = frozenset()) -> None:
        seats: tuple[Seat, Seat] = (0, 1)
        for seat in seats:
            player = self.state.players[seat]
            destroyed = tuple(
                card
                for card in player.board
                if card.definition.kind == CardKind.FOLLOWER
                and (
                    card.health <= 0
                    or (
                        card.instance_id in forced
                        and not (card.evolution == Evolution.SUPER and seat == self.state.active)
                    )
                )
            )
            if not destroyed:
                continue
            if any(card.owner != seat or card.controller != seat for card in destroyed):
                raise BattleUnsupportedError("R16.90", "支配権が移動したフォロワーの破壊")
            survivors = tuple(card for card in player.board if card not in destroyed)
            self.state = replace_player(
                self.state,
                seat,
                replace(player, board=survivors, discard=(*player.discard, *destroyed)),
            )
            for card in destroyed:
                self.events.append(Event(EventKind.DESTROYED, seat, public_card=card))
                self.pending.extend(abilities(card, (Trigger.LAST_WORDS,)))

    def _effect(self, pending: PendingAbility, effect: Effect) -> None:
        actor = pending.source.controller
        rival = other_seat(actor)
        if effect.kind == EffectKind.DRAW:
            for _ in range(effect.amount):
                player = self.state.players[actor]
                if not player.deck:
                    raise BattleUnsupportedError("R08.02", "能力の空ドローと解決・終局の順序")
                player, event = draw_one(player, actor, self.state.ruleset.hand_limit)
                self.state = replace_player(self.state, actor, player)
                self.events.append(event)
        elif effect.kind == EffectKind.HEAL:
            self.heal(actor, effect.amount)
        elif effect.target == EffectTarget.CHOSEN_FOLLOWER:
            if pending.target_id is None:
                # 対象が最初から存在しない場合に許される選択型ファンファーレ。
                if pending.ability.trigger == Trigger.FANFARE:
                    return
                raise BattleUnsupportedError("R05.02", "選択対象が指定されていない効果")
            for slot, card in enumerate(self.state.players[rival].board):
                if card.instance_id == pending.target_id:
                    self.damage_follower(actor, rival, slot, effect.amount)
                    self.destroy_followers()
                    return
            raise BattleUnsupportedError("R16.91", "解決中に選択対象が消失")
        else:
            target = rival if effect.target == EffectTarget.ENEMY_LEADER else actor
            self.damage_leader(actor, target, effect.amount)

    def resolve(self) -> None:
        processed = 0
        while self.pending:
            if len(self.pending) != 1:
                raise BattleUnsupportedError("R16.90", "複数の誘発能力の優先順位")
            processed += 1
            if processed > 128:
                raise BattleUnsupportedError("R16.01", "誘発の検証上限に到達")
            pending = self.pending.pop()
            for index, effect in enumerate(pending.ability.effects):
                self._effect(pending, effect)
                if any(player.health <= 0 for player in self.state.players) and (
                    index + 1 < len(pending.ability.effects) or self.pending
                ):
                    raise BattleUnsupportedError("R16.90", "致死と残りの能力解決の前後")
            self.events.append(
                Event(
                    EventKind.EFFECT_RESOLVED, pending.source.controller, public_card=pending.source
                )
            )

    def commit(self, actor: Seat) -> Transition:
        if self.pending and any(player.health <= 0 for player in self.state.players):
            raise BattleUnsupportedError("R16.90", "致死と誘発解決の順序")
        self.resolve()
        if all(player.health <= 0 for player in self.state.players):
            raise BattleUnsupportedError("R08.03", "同時致死の条件照合")
        outcome = leader_health_outcome(self.state)
        if outcome is not None:
            terminal = finish(self.state, outcome, actor)
            return Transition(terminal.state, (*self.events, *terminal.events))
        return Transition(replace(self.state, decision=self.state.decision + 1), tuple(self.events))

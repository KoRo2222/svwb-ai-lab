"""効果の逐次処理と誘発の待機。暫定状態は行動単位で確定する。"""

from collections import deque
from dataclasses import dataclass, field, replace
from random import Random
from typing import cast

from .choices import choice_actions, enemy_followers, instance_ids, selectable
from .errors import BattleUnsupportedError as BattleUnsupportedError
from .model import (
    Action,
    CardDefinition,
    CardInstance,
    CardKind,
    ChoiceContinuation,
    Effect,
    EffectKind,
    EffectTarget,
    EndReason,
    Event,
    EventKind,
    Evolution,
    GameState,
    Keyword,
    Outcome,
    PendingAbility,
    Phase,
    PlayerState,
    RandomState,
    Seat,
    Target,
    Transition,
    Trigger,
)
from .transitions import (
    draw_one,
    empty_draw_outcome,
    finish,
    leader_health_outcome,
    loss_outcome,
    other_seat,
    replace_player,
)
from .zones import create_instance


def abilities(
    source: CardInstance, triggers: tuple[Trigger, ...], target_ids: tuple[int, ...] = ()
) -> tuple[PendingAbility, ...]:
    return tuple(
        PendingAbility(source, ability, target_ids)
        for ability in source.definition.abilities
        if ability.trigger in triggers
    )


def turn_abilities(state: GameState, seat: Seat, trigger: Trigger) -> tuple[PendingAbility, ...]:
    player = state.players[seat]
    return tuple(
        item
        for card in player.board
        for item in abilities(card, (trigger,))
        if (
            item.ability.leader_health_at_most is None
            or player.health <= item.ability.leader_health_at_most
        )
        and (
            item.ability.requires_evolution is None
            or item.source.evolution == item.ability.requires_evolution
        )
    )


@dataclass(slots=True)
class Resolution:
    state: GameState
    events: list[Event] = field(default_factory=list)
    pending: deque[tuple[PendingAbility, ...]] = field(default_factory=deque)
    processed: int = 0
    simultaneous_lethal: bool = False
    field_limit: int | None = None
    forced_outcome: Outcome | None = None

    def enqueue(self, group: tuple[PendingAbility, ...]) -> None:
        if group:
            self.pending.append(group)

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

    @staticmethod
    def _leader_damage(player: PlayerState, amount: int) -> tuple[PlayerState, int]:
        if player.barrier:
            if amount == 0:
                raise BattleUnsupportedError("R16.90", "リーダーのバリアと0ダメージの適用順")
            return replace(player, barrier=False), 0
        return replace(player, health=player.health - amount), amount

    def damage_leader(self, source: Seat, target: Seat, amount: int) -> int:
        player = self.state.players[target]
        player, actual = self._leader_damage(player, amount)
        self.state = replace_player(self.state, target, player)
        self.events.append(Event(EventKind.DAMAGE, source, amount=actual, target=Target(target)))
        return actual

    def damage_leaders(self, source: Seat, amount: int) -> int:
        first, second = self.state.players
        left, left_damage = self._leader_damage(first, amount)
        right, right_damage = self._leader_damage(second, amount)
        players = (left, right)
        self.state = replace(self.state, players=players)
        self.simultaneous_lethal = all(player.health <= 0 for player in players)
        self.events.append(
            Event(
                EventKind.LEADERS_DAMAGED,
                source,
                amount=left_damage if left_damage == right_damage else None,
                amounts=(left_damage, right_damage),
            )
        )
        return left_damage + right_damage

    def damage_follower(self, source: Seat, target: Seat, slot: int, amount: int) -> int:
        card = self.state.players[target].board[slot]
        shielding = card.has_barrier
        immune = card.evolution == Evolution.SUPER and card.controller == self.state.active
        if shielding and (amount == 0 or immune):
            raise BattleUnsupportedError("R16.90", "バリアと0ダメージ・超進化の適用順")
        used_barrier = shielding and amount > 0
        actual = 0 if immune or used_barrier else amount
        self.update_card(
            target,
            slot,
            replace(
                card,
                damage=card.damage + actual,
                barrier_used=card.barrier_used or used_barrier,
                barrier_granted=card.barrier_granted and not used_barrier,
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

    def _grant_barrier(self, source: Seat, target: Target) -> None:
        player = self.state.players[target.seat]
        card = player.board[target.slot] if target.slot is not None else None
        has_barrier = player.barrier if card is None else card.has_barrier
        if has_barrier:
            raise BattleUnsupportedError("R09.92", "既にバリアがある対象へ再付与する場合")
        if target.slot is None:
            self.state = replace_player(self.state, target.seat, replace(player, barrier=True))
        else:
            assert card is not None
            card = replace(card, barrier_granted=True)
            self.update_card(target.seat, target.slot, card)
        self.events.append(
            Event(EventKind.BARRIER_GRANTED, source, public_card=card, target=target)
        )

    def _summon(self, actor: Seat, definition: CardDefinition, count: int) -> None:
        if self.field_limit is None:
            raise ValueError("場に出すには対象版の場の上限が必要です")
        self.state.ruleset.require(definition.required_rules)
        player = self.state.players[actor]
        added = []
        for _ in range(min(count, self.field_limit - len(player.board))):
            self.state, card = create_instance(self.state, definition, actor, actor)
            added.append(card)
            self.events.append(Event(EventKind.SUMMONED, actor, public_card=card))
        if added:
            self.state = replace_player(
                self.state, actor, replace(player, board=(*player.board, *added))
            )

    def _transform(self, slots: tuple[tuple[Seat, int], ...], definition: CardDefinition) -> None:
        self.state.ruleset.require(definition.required_rules)
        for seat, slot in slots:
            original = self.state.players[seat].board[slot]
            if (
                original.owner != seat
                or original.controller != seat
                or original.evolution != Evolution.BASE
                or (
                    seat == self.state.active
                    and definition.keywords & {Keyword.STORM, Keyword.RUSH}
                )
            ):
                raise BattleUnsupportedError("R15.90", "進化・支配権・即時攻撃能力と変身の相互作用")
            self.state, card = create_instance(self.state, definition, original.owner, seat)
            card = replace(card, transformed_turn=self.state.players[seat].turns_taken)
            self.update_card(seat, slot, card)
            self.events.append(
                Event(EventKind.TRANSFORMED, seat, public_card=card, target=Target(seat, slot))
            )

    def destroy_followers(self, forced: frozenset[int] = frozenset()) -> None:
        group: list[PendingAbility] = []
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
                group.extend(abilities(card, (Trigger.LAST_WORDS,)))
        self.enqueue(tuple(group))

    def _follower_slots(self, ids: tuple[int, ...]) -> tuple[tuple[Seat, int], ...]:
        seats: tuple[Seat, ...] = (0, 1)
        by_id = {
            card.instance_id: (seat, slot)
            for seat in seats
            for slot, card in enumerate(self.state.players[seat].board)
            if card.definition.kind == CardKind.FOLLOWER
        }
        if any(instance_id not in by_id for instance_id in ids):
            raise BattleUnsupportedError("R16.91", "解決中に選択対象が消失")
        return tuple(by_id[instance_id] for instance_id in ids)

    def _banish(self, slots: tuple[tuple[Seat, int], ...]) -> None:
        seats: tuple[Seat, Seat] = (0, 1)
        for seat in seats:
            selected = {slot for target, slot in slots if target == seat}
            if not selected:
                continue
            player = self.state.players[seat]
            removed = tuple(player.board[slot] for slot in sorted(selected))
            if any(card.owner != seat or card.controller != seat for card in removed):
                raise BattleUnsupportedError("R16.90", "支配権が移動したフォロワーの消滅")
            survivors = tuple(
                card for index, card in enumerate(player.board) if index not in selected
            )
            self.state = replace_player(
                self.state,
                seat,
                replace(player, board=survivors, banished=(*player.banished, *removed)),
            )
            self.events.extend(
                Event(EventKind.BANISHED, seat, public_card=card) for card in removed
            )

    def _reveal_after_damage(self, source: CardInstance, actual: int) -> None:
        if Keyword.STEALTH not in source.definition.keywords:
            return
        seat = source.controller
        for slot, card in enumerate(self.state.players[seat].board):
            if card.instance_id == source.instance_id and card.has_stealth:
                if actual == 0:
                    raise BattleUnsupportedError("R09.91", "ダメージが0になった場合の潜伏解除")
                self.update_card(seat, slot, replace(card, stealth_lost=True))
                return

    def _effect(
        self, pending: PendingAbility, effect: Effect, selected: tuple[int, ...] | None = None
    ) -> None:
        actor = pending.source.controller
        rival = other_seat(actor)
        if effect.kind == EffectKind.DRAW:
            for _ in range(effect.amount):
                player = self.state.players[actor]
                if not player.deck:
                    self.forced_outcome = empty_draw_outcome(player, actor)
                    break
                player, event = draw_one(player, actor, self.state.ruleset.hand_limit)
                self.state = replace_player(self.state, actor, player)
                self.events.append(event)
        elif effect.kind == EffectKind.HEAL:
            self.heal(actor, effect.amount)
        elif effect.kind == EffectKind.SUMMON:
            assert effect.card is not None
            self._summon(actor, effect.card, effect.amount)
        elif effect.kind == EffectKind.GRANT_BARRIER and effect.target == EffectTarget.OWN_LEADER:
            self._grant_barrier(actor, Target(actor))
        elif effect.target == EffectTarget.BOTH_LEADERS:
            actual = self.damage_leaders(actor, effect.amount)
            if self.simultaneous_lethal and pending.ability.trigger != Trigger.ATTACK:
                raise BattleUnsupportedError("R08.03", "攻撃時以外の同時致死の条件照合")
            self._reveal_after_damage(pending.source, actual)
        elif effect.target in (EffectTarget.OWN_LEADER, EffectTarget.ENEMY_LEADER):
            target = rival if effect.target == EffectTarget.ENEMY_LEADER else actor
            actual = self.damage_leader(actor, target, effect.amount)
            self._reveal_after_damage(pending.source, actual)
        else:
            ids = pending.target_ids if selected is None else selected
            if effect.target == EffectTarget.SOURCE_FOLLOWER:
                ids = (pending.source.instance_id,)
            elif effect.target == EffectTarget.RANDOM_ENEMY_FOLLOWER:
                candidates = enemy_followers(self.state, actor, chosen=False)
                if not candidates:
                    return
                rng = Random(0)
                rng.setstate(self.state.rng_state)
                ids = instance_ids(self.state, (rng.choice(candidates),))
                self.state = replace(self.state, rng_state=cast(RandomState, rng.getstate()))
            elif effect.target == EffectTarget.ATTACK_OPPONENT and not ids:
                raise BattleUnsupportedError("R06.91", "フォロワーを対象としない攻撃時能力")
            slots = self._follower_slots(ids)
            if effect.kind == EffectKind.DESTROY:
                self.destroy_followers(frozenset(ids))
            elif effect.kind == EffectKind.BANISH:
                self._banish(slots)
            elif effect.kind == EffectKind.TRANSFORM:
                assert effect.card is not None
                self._transform(slots, effect.card)
            elif effect.kind == EffectKind.GRANT_BARRIER:
                for seat, slot in slots:
                    self._grant_barrier(actor, Target(seat, slot))
            else:
                damage = sum(
                    self.damage_follower(actor, seat, slot, effect.amount) for seat, slot in slots
                )
                if slots:
                    self._reveal_after_damage(pending.source, damage)
                    self.destroy_followers()

    def _resolve_ability(
        self,
        pending: PendingAbility,
        start: int,
        selected: tuple[int, ...] | None,
        super_defender: int | None = None,
    ) -> tuple[PendingAbility, int] | None:
        for index in range(start, len(pending.ability.effects)):
            effect = pending.ability.effects[index]
            if effect.selection is not None and selected is None:
                if not selectable(self.state, pending.source.controller, effect.selection):
                    raise BattleUnsupportedError("R05.90", "追加の必須選択に必要な対象が不足")
                return pending, index
            self._effect(pending, effect, selected)
            selected = None
            has_tail = index + 1 < len(pending.ability.effects)
            if (
                super_defender is not None
                and has_tail
                and any(
                    event.kind == EventKind.DESTROYED
                    and event.public_card is not None
                    and event.public_card.instance_id == super_defender
                    for event in self.events
                )
            ):
                raise BattleUnsupportedError(
                    "R08.90", "超進化の追加ダメージと残りの攻撃時効果の順序"
                )
            if (
                self.forced_outcome or any(player.health <= 0 for player in self.state.players)
            ) and (has_tail or self.pending):
                raise BattleUnsupportedError("R16.90", "致死と残りの能力解決の前後")
        self.events.append(
            Event(EventKind.EFFECT_RESOLVED, pending.source.controller, public_card=pending.source)
        )
        return None

    def resolve(
        self, *, window_limit: int | None = None, super_defender: int | None = None
    ) -> tuple[PendingAbility, int] | None:
        windows = 0
        while self.pending and (window_limit is None or windows < window_limit):
            group = self.pending.popleft()
            windows += 1
            if len(group) != 1:
                raise BattleUnsupportedError("R16.90", "複数の誘発能力の優先順位")
            self.processed += 1
            if self.processed > 128:
                raise BattleUnsupportedError("R16.01", "誘発の検証上限に到達")
            paused = self._resolve_ability(group[0], 0, None, super_defender)
            if paused is not None:
                return paused
        return None

    def commit(self, actor: Seat, origin: GameState | None = None) -> Transition:
        if self.pending and any(player.health <= 0 for player in self.state.players):
            raise BattleUnsupportedError("R16.90", "致死と誘発解決の順序")
        paused = self.resolve()
        if paused is not None:
            return self._pause(origin, paused)
        return self._complete(actor)

    def _pause(self, origin: GameState | None, paused: tuple[PendingAbility, int]) -> Transition:
        item, index = paused
        actor = item.source.controller
        if origin is None or actor != origin.active:
            raise BattleUnsupportedError("R05.90", "この誘発の追加選択と再開順")
        continuation = ChoiceContinuation(
            self.state,
            item,
            index,
            tuple(self.pending),
            tuple(self.events),
            self.processed,
            actor,
            origin.continuation.step + 1 if origin.continuation else 1,
            self.field_limit,
        )
        return Transition(
            replace(origin, phase=Phase.CHOICE, continuation=continuation),
            (),
        )

    def _complete(self, actor: Seat) -> Transition:
        outcome: Outcome | None
        if self.forced_outcome is not None:
            outcome = self.forced_outcome
        elif self.simultaneous_lethal:
            outcome = loss_outcome(self.state.active, EndReason.LEADER_HEALTH)
        elif all(player.health <= 0 for player in self.state.players):
            raise BattleUnsupportedError("R08.03", "同時致死の条件照合")
        else:
            outcome = leader_health_outcome(self.state)
        if outcome is not None:
            terminal = finish(self.state, outcome, actor)
            return Transition(terminal.state, (*self.events, *terminal.events))
        return Transition(replace(self.state, decision=self.state.decision + 1), tuple(self.events))


def resume_choice(state: GameState, action: Action) -> Transition:
    continuation = state.continuation
    if continuation is None or action not in choice_actions(state, action.actor):
        raise ValueError("現在の追加選択ではこの対象を選べません")
    staged = continuation.staged
    resolution = Resolution(
        staged,
        list(continuation.events),
        deque(continuation.queue),
        continuation.processed,
        field_limit=continuation.field_limit,
    )
    paused = resolution._resolve_ability(
        continuation.ability, continuation.effect_index, instance_ids(staged, action.targets)
    )
    if paused is not None:
        return resolution._pause(state, paused)
    return resolution.commit(action.actor, state)

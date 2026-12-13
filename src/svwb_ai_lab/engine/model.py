"""不変の対戦状態とプレイヤー視点の値。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .rules import Ruleset

type Seat = Literal[0, 1]
type RandomState = tuple[int, tuple[int, ...], float | None]


class CardKind(StrEnum):
    FOLLOWER = "follower"
    SPELL = "spell"
    AMULET = "amulet"


class Keyword(StrEnum):
    WARD = "ward"
    STORM = "storm"
    RUSH = "rush"
    BANE = "bane"
    DRAIN = "drain"
    AURA = "aura"
    BARRIER = "barrier"
    INTIMIDATE = "intimidate"
    STEALTH = "stealth"


class Trigger(StrEnum):
    SPELL = "spell"
    FANFARE = "fanfare"
    LAST_WORDS = "last_words"
    EVOLVE = "evolve"
    SUPER_EVOLVE = "super_evolve"
    TURN_START = "turn_start"
    TURN_END = "turn_end"
    ATTACK = "attack"
    CLASH = "clash"


class EffectKind(StrEnum):
    DAMAGE = "damage"
    HEAL = "heal"
    DRAW = "draw"
    DESTROY = "destroy"
    BANISH = "banish"
    GRANT_BARRIER = "grant_barrier"
    SUMMON = "summon"
    TRANSFORM = "transform"


class EffectTarget(StrEnum):
    OWN_LEADER = "own_leader"
    ENEMY_LEADER = "enemy_leader"
    BOTH_LEADERS = "both_leaders"
    CHOSEN_FOLLOWER = "chosen_follower"
    ATTACK_OPPONENT = "attack_opponent"
    RANDOM_ENEMY_FOLLOWER = "random_enemy_follower"
    SOURCE_FOLLOWER = "source_follower"
    OWN_BOARD = "own_board"


@dataclass(frozen=True, slots=True)
class Selection:
    minimum: int
    maximum: int

    def __post_init__(self) -> None:
        if (
            type(self.minimum) is not int
            or type(self.maximum) is not int
            or not 0 <= self.minimum <= self.maximum
            or self.maximum == 0
        ):
            raise ValueError("対象の選択数が無効です")


@dataclass(frozen=True, slots=True)
class Effect:
    kind: EffectKind
    amount: int
    target: EffectTarget = EffectTarget.OWN_LEADER
    selection: Selection | None = None
    card: CardDefinition | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, EffectKind) or not isinstance(self.target, EffectTarget):
            raise ValueError("未対応の効果または対象です")
        if type(self.amount) is not int or self.amount <= 0:
            raise ValueError("効果量は正の整数が必要です")
        if (
            self.kind in (EffectKind.HEAL, EffectKind.DRAW)
            and self.target != EffectTarget.OWN_LEADER
        ):
            raise ValueError("回復とドローは自分のリーダー側の処理に限定しています")
        if self.kind in (EffectKind.DESTROY, EffectKind.BANISH, EffectKind.TRANSFORM) and (
            self.amount != 1
            or self.target
            in (EffectTarget.OWN_LEADER, EffectTarget.ENEMY_LEADER, EffectTarget.BOTH_LEADERS)
        ):
            raise ValueError("破壊・消滅・変身はフォロワーに適用し、効果量は1を指定してください")
        if (self.target == EffectTarget.OWN_BOARD) != (self.kind == EffectKind.SUMMON):
            raise ValueError("場への生成には自分の場を指定してください")
        if self.kind == EffectKind.GRANT_BARRIER and (
            self.amount != 1
            or self.target not in (EffectTarget.OWN_LEADER, EffectTarget.SOURCE_FOLLOWER)
        ):
            raise ValueError("バリアの付与先は自分のリーダーまたは能力の発生元です")
        uses_card = self.kind in (EffectKind.SUMMON, EffectKind.TRANSFORM)
        if uses_card and (
            not isinstance(self.card, CardDefinition) or self.card.kind == CardKind.SPELL
        ):
            raise ValueError("場に置けるカード定義を指定してください")
        if not uses_card and self.card is not None:
            raise ValueError("カード定義は生成または変身で指定してください")
        if self.selection is not None and (
            not isinstance(self.selection, Selection) or self.target != EffectTarget.CHOSEN_FOLLOWER
        ):
            raise ValueError("追加選択は選択対象を取る効果に指定してください")


@dataclass(frozen=True, slots=True)
class Ability:
    trigger: Trigger
    effects: tuple[Effect, ...]
    target_count: int = 1
    leader_health_at_most: int | None = None
    requires_evolution: Evolution | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.trigger, Trigger) or not self.effects:
            raise ValueError("未対応の誘発条件、または空の能力です")
        if self.trigger not in (Trigger.SPELL, Trigger.FANFARE) and self.needs_target:
            raise ValueError("使用時の選択はスペルとファンファーレに指定してください")
        if type(self.target_count) is not int or self.target_count <= 0:
            raise ValueError("使用時の対象数は正の整数を指定してください")
        if self.target_count != 1 and not self.needs_target:
            raise ValueError("対象を選ばない能力には対象数を指定できません")
        if self.leader_health_at_most is not None and (
            self.trigger not in (Trigger.TURN_START, Trigger.TURN_END)
            or type(self.leader_health_at_most) is not int
            or self.leader_health_at_most <= 0
        ):
            raise ValueError("体力条件はターン開始時・終了時の能力に正の整数で指定してください")
        if self.requires_evolution is not None and (
            not isinstance(self.requires_evolution, Evolution)
            or self.trigger not in (Trigger.TURN_START, Trigger.TURN_END)
        ):
            raise ValueError("進化段階の条件はターン開始時・終了時の能力に指定してください")
        if self.trigger not in (Trigger.ATTACK, Trigger.CLASH) and any(
            effect.target == EffectTarget.ATTACK_OPPONENT for effect in self.effects
        ):
            raise ValueError("交戦相手を対象にできるのは攻撃時・交戦時の能力です")

    @property
    def needs_target(self) -> bool:
        return any(
            effect.target == EffectTarget.CHOSEN_FOLLOWER and effect.selection is None
            for effect in self.effects
        )


@dataclass(frozen=True, slots=True)
class CardDefinition:
    card_id: str
    revision: str
    name: str
    copy_group: str
    faction: str | None
    cost: int
    attack: int
    health: int
    token: bool = False
    required_rules: frozenset[str] = frozenset()
    kind: CardKind = CardKind.FOLLOWER
    keywords: frozenset[Keyword] = frozenset()
    abilities: tuple[Ability, ...] = ()
    direct_summon_turn: int | None = None

    def __post_init__(self) -> None:
        if not all(
            value.strip() for value in (self.card_id, self.revision, self.name, self.copy_group)
        ):
            raise ValueError("カードの識別情報を指定してください")
        if not isinstance(self.kind, CardKind) or any(
            not isinstance(keyword, Keyword) for keyword in self.keywords
        ):
            raise ValueError("未対応のカード種別またはキーワードです")
        if self.cost < 0 or self.attack < 0 or self.health < 0:
            raise ValueError("カードの基本値が無効です")
        if self.kind == CardKind.FOLLOWER and self.health == 0:
            raise ValueError("フォロワーの基本体力は正の値が必要です")
        if self.direct_summon_turn is not None and (
            type(self.direct_summon_turn) is not int
            or self.direct_summon_turn <= 0
            or self.kind == CardKind.SPELL
            or self.token
        ):
            raise ValueError(
                "直接召喚の自ターンはデッキに入る場のカードへ正の整数で指定してください"
            )
        if self.kind != CardKind.FOLLOWER and (self.attack or self.health or self.keywords):
            raise ValueError("フォロワー以外に戦闘値やキーワードは指定できません")
        if self.kind == CardKind.SPELL:
            if len(self.abilities) != 1 or self.abilities[0].trigger != Trigger.SPELL:
                raise ValueError("スペルには使用時の効果を1つ指定してください")
        elif any(ability.trigger == Trigger.SPELL for ability in self.abilities):
            raise ValueError("スペル使用時の効果はスペルにのみ指定できます")
        if self.kind == CardKind.AMULET and any(
            ability.trigger in (Trigger.EVOLVE, Trigger.SUPER_EVOLVE, Trigger.ATTACK, Trigger.CLASH)
            for ability in self.abilities
        ):
            raise ValueError("アミュレットに進化時・攻撃時・交戦時能力は指定できません")


class Evolution(StrEnum):
    BASE = "base"
    EVOLVED = "evolved"
    SUPER = "super"


@dataclass(frozen=True, slots=True)
class CardInstance:
    instance_id: int
    definition: CardDefinition
    owner: Seat
    controller: Seat
    damage: int = 0
    entered_turn: int | None = None
    attacked_turn: int | None = None
    evolution: Evolution = Evolution.BASE
    barrier_used: bool = False
    stealth_lost: bool = False
    barrier_granted: bool = False
    transformed_turn: int | None = None

    @property
    def has_barrier(self) -> bool:
        return self.barrier_granted or (
            Keyword.BARRIER in self.definition.keywords and not self.barrier_used
        )

    @property
    def has_stealth(self) -> bool:
        return not self.stealth_lost and Keyword.STEALTH in self.definition.keywords

    @property
    def bonus(self) -> int:
        return {Evolution.BASE: 0, Evolution.EVOLVED: 2, Evolution.SUPER: 3}[self.evolution]

    @property
    def attack(self) -> int:
        return self.definition.attack + self.bonus

    @property
    def health(self) -> int:
        return self.definition.health + self.bonus - self.damage


@dataclass(frozen=True, slots=True)
class PendingAbility:
    source: CardInstance
    ability: Ability
    target_ids: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class PlayerState:
    faction: str
    health: int
    deck: tuple[CardInstance, ...]
    hand: tuple[CardInstance, ...]
    board: tuple[CardInstance, ...] = ()
    discard: tuple[CardInstance, ...] = ()
    resource: int = 0
    resource_max: int = 0
    turns_taken: int = 0
    extra_pp_active: bool = False
    extra_pp_first_use: int | None = None
    extra_pp_uses: int = 0
    ep: int = 0
    sep: int = 0
    evolved_turn: int | None = None
    banished: tuple[CardInstance, ...] = ()
    barrier: bool = False
    direct_summon_checked_turn: int | None = None


class Phase(StrEnum):
    PREPARATION = "preparation"
    OPENING = "opening"
    MULLIGAN = "mulligan"
    MULLIGAN_LOCKED = "mulligan_locked"
    TURN = "turn"
    CHOICE = "choice"
    FINISHED = "finished"
    INTERRUPTED = "interrupted"


class MatchPurpose(StrEnum):
    FIXTURE = "fixture"
    OFFICIAL = "official"
    TRAINING = "training"
    EVALUATION = "evaluation"


class EndReason(StrEnum):
    CONCESSION = "concession"
    EMPTY_DECK = "empty_deck"
    TURN_LIMIT = "turn_limit"
    RULE_RESULT = "rule_result"
    LEADER_HEALTH = "leader_health"


class OutcomeKind(StrEnum):
    SEAT_0_WIN = "seat_0_win"
    SEAT_1_WIN = "seat_1_win"
    BOTH_LOSE = "both_lose"
    DRAW = "draw"


@dataclass(frozen=True, slots=True)
class Outcome:
    kind: OutcomeKind
    reason: EndReason

    @property
    def winner(self) -> Seat | None:
        if self.kind == OutcomeKind.SEAT_0_WIN:
            return 0
        if self.kind == OutcomeKind.SEAT_1_WIN:
            return 1
        return None


class SimulationStop(StrEnum):
    BUDGET = "budget"
    ABORTED = "aborted"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class GameState:
    ruleset: Ruleset
    players: tuple[PlayerState, PlayerState]
    active: Seat
    phase: Phase
    decision: int
    rng_state: RandomState
    outcome: Outcome | None = None
    simulation_stop: SimulationStop | None = None
    mulligan_selections: tuple[tuple[int, ...] | None, tuple[int, ...] | None] = (None, None)
    first_seat: Seat | None = None
    continuation: ChoiceContinuation | None = None
    next_instance_id: int | None = None

    def __post_init__(self) -> None:
        if (self.phase == Phase.FINISHED) != (self.outcome is not None):
            raise ValueError("対戦結果は終局状態でのみ設定できます")
        if (self.phase == Phase.INTERRUPTED) != (self.simulation_stop is not None):
            raise ValueError("停止理由は中断状態でのみ設定できます")
        submitted = sum(selection is not None for selection in self.mulligan_selections)
        if self.phase == Phase.MULLIGAN_LOCKED and submitted != 2:
            raise ValueError("引き直しの確定には両席の入力が必要です")
        if self.phase == Phase.MULLIGAN and submitted == 2:
            raise ValueError("両席が入力したら引き直しの確定状態へ進めてください")
        if self.phase not in (Phase.MULLIGAN, Phase.MULLIGAN_LOCKED) and submitted:
            raise ValueError("引き直しの回答は引き直し中にのみ保持できます")
        if (self.phase == Phase.CHOICE) != (self.continuation is not None):
            raise ValueError("効果解決の再開情報は選択中にのみ保持できます")


class ActionKind(StrEnum):
    END_TURN = "end_turn"
    CONCEDE = "concede"
    PLAY = "play"
    ATTACK = "attack"
    EVOLVE = "evolve"
    SUPER_EVOLVE = "super_evolve"
    SELECT = "select"


@dataclass(frozen=True, slots=True)
class Target:
    seat: Seat
    slot: int | None = None


@dataclass(frozen=True, slots=True)
class Action:
    actor: Seat
    decision: int
    kind: ActionKind
    source: int | None = None
    target: Target | None = None
    targets: tuple[Target, ...] = ()
    choice_step: int = 0

    @property
    def action_id(self) -> str:
        key = f"{self.actor}/{self.decision}/{self.kind}"
        if self.choice_step:
            key += f"/choice/{self.choice_step}"
        if self.source is not None:
            key += f"/{self.source}"
        if self.target is not None:
            target_slot = "leader" if self.target.slot is None else str(self.target.slot)
            key += f"/{self.target.seat}/{target_slot}"
        for target in self.targets:
            key += f"/{target.seat}/{target.slot}"
        return key


@dataclass(frozen=True, slots=True)
class BlockedAction:
    action: Action
    rule_id: str


class EventKind(StrEnum):
    TURN_STARTED = "turn_started"
    CARD_DRAWN = "card_drawn"
    DRAW_OVERFLOW = "draw_overflow"
    FINISHED = "finished"
    CARD_PLAYED = "card_played"
    ATTACKED = "attacked"
    DAMAGE = "damage"
    LEADERS_DAMAGED = "leaders_damaged"
    HEALED = "healed"
    DESTROYED = "destroyed"
    BANISHED = "banished"
    SUMMONED = "summoned"
    DIRECT_SUMMONED = "direct_summoned"
    TRANSFORMED = "transformed"
    BARRIER_GRANTED = "barrier_granted"
    EVOLVED = "evolved"
    SUPER_EVOLVED = "super_evolved"
    EFFECT_RESOLVED = "effect_resolved"


@dataclass(frozen=True, slots=True)
class Event:
    kind: EventKind
    seat: Seat
    private_card: CardInstance | None = None
    public_card: CardInstance | None = None
    amount: int | None = None
    target: Target | None = None
    amounts: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class ChoiceContinuation:
    staged: GameState
    ability: PendingAbility
    effect_index: int
    queue: tuple[tuple[PendingAbility, ...], ...]
    events: tuple[Event, ...]
    processed: int
    actor: Seat
    step: int
    field_limit: int | None


@dataclass(frozen=True, slots=True)
class Transition:
    state: GameState
    events: tuple[Event, ...]


@dataclass(frozen=True, slots=True)
class CardView:
    card_id: str
    revision: str
    name: str
    cost: int
    attack: int
    health: int
    kind: CardKind = CardKind.FOLLOWER
    keywords: tuple[Keyword, ...] = ()
    evolution: Evolution = Evolution.BASE


@dataclass(frozen=True, slots=True)
class PlayerView:
    faction: str
    health: int
    resource: int
    resource_max: int
    turns_taken: int
    hand_count: int
    deck_count: int
    discard_count: int
    board: tuple[CardView, ...]
    ep: int = 0
    sep: int = 0
    barrier: bool = False


@dataclass(frozen=True, slots=True)
class Observation:
    seat: Seat
    active: Seat
    phase: Phase
    decision: int
    players: tuple[PlayerView, PlayerView]
    hand: tuple[CardView, ...]
    actions: tuple[Action, ...]
    outcome: Outcome | None
    simulation_stop: SimulationStop | None
    blocked_actions: tuple[BlockedAction, ...] = ()


@dataclass(frozen=True, slots=True)
class ObservedEvent:
    kind: EventKind
    seat: Seat
    card: CardView | None
    amount: int | None = None
    target: Target | None = None
    amounts: tuple[int, int] | None = None

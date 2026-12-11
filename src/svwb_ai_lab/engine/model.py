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


class Trigger(StrEnum):
    SPELL = "spell"
    FANFARE = "fanfare"
    LAST_WORDS = "last_words"
    EVOLVE = "evolve"
    SUPER_EVOLVE = "super_evolve"
    TURN_START = "turn_start"
    TURN_END = "turn_end"


class EffectKind(StrEnum):
    DAMAGE = "damage"
    HEAL = "heal"
    DRAW = "draw"


class EffectTarget(StrEnum):
    OWN_LEADER = "own_leader"
    ENEMY_LEADER = "enemy_leader"
    CHOSEN_FOLLOWER = "chosen_follower"


@dataclass(frozen=True, slots=True)
class Effect:
    kind: EffectKind
    amount: int
    target: EffectTarget = EffectTarget.OWN_LEADER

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


@dataclass(frozen=True, slots=True)
class Ability:
    trigger: Trigger
    effects: tuple[Effect, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.trigger, Trigger) or not self.effects:
            raise ValueError("未対応の誘発条件、または空の能力です")
        if self.trigger not in (Trigger.SPELL, Trigger.FANFARE) and self.needs_target:
            raise ValueError("途中の追加選択を含む能力は未対応です")

    @property
    def needs_target(self) -> bool:
        return any(effect.target == EffectTarget.CHOSEN_FOLLOWER for effect in self.effects)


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
        if self.kind != CardKind.FOLLOWER and (self.attack or self.health or self.keywords):
            raise ValueError("フォロワー以外に戦闘値やキーワードは指定できません")
        if self.kind == CardKind.SPELL:
            if len(self.abilities) != 1 or self.abilities[0].trigger != Trigger.SPELL:
                raise ValueError("スペルには使用時の効果を1つ指定してください")
        elif any(ability.trigger == Trigger.SPELL for ability in self.abilities):
            raise ValueError("スペル使用時の効果はスペルにのみ指定できます")
        if self.kind == CardKind.AMULET and any(
            ability.trigger in (Trigger.EVOLVE, Trigger.SUPER_EVOLVE) for ability in self.abilities
        ):
            raise ValueError("アミュレットに進化時能力は指定できません")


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


class Phase(StrEnum):
    PREPARATION = "preparation"
    OPENING = "opening"
    MULLIGAN = "mulligan"
    MULLIGAN_LOCKED = "mulligan_locked"
    TURN = "turn"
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


class ActionKind(StrEnum):
    END_TURN = "end_turn"
    CONCEDE = "concede"
    PLAY = "play"
    ATTACK = "attack"
    EVOLVE = "evolve"
    SUPER_EVOLVE = "super_evolve"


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

    @property
    def action_id(self) -> str:
        key = f"{self.actor}/{self.decision}/{self.kind}"
        if self.source is not None:
            key += f"/{self.source}"
        if self.target is not None:
            target_slot = "leader" if self.target.slot is None else str(self.target.slot)
            key += f"/{self.target.seat}/{target_slot}"
        return key


class EventKind(StrEnum):
    TURN_STARTED = "turn_started"
    CARD_DRAWN = "card_drawn"
    DRAW_OVERFLOW = "draw_overflow"
    FINISHED = "finished"
    CARD_PLAYED = "card_played"
    ATTACKED = "attacked"
    DAMAGE = "damage"
    HEALED = "healed"
    DESTROYED = "destroyed"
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


@dataclass(frozen=True, slots=True)
class ObservedEvent:
    kind: EventKind
    seat: Seat
    card: CardView | None
    amount: int | None = None
    target: Target | None = None

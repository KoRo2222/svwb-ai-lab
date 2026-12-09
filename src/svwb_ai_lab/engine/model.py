"""不変の対戦状態とプレイヤー視点の値。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .rules import Ruleset

type Seat = Literal[0, 1]
type RandomState = tuple[int, tuple[int, ...], float | None]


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

    def __post_init__(self) -> None:
        if not all(
            value.strip() for value in (self.card_id, self.revision, self.name, self.copy_group)
        ):
            raise ValueError("カードの識別情報を指定してください")
        if self.cost < 0 or self.attack < 0 or self.health <= 0:
            raise ValueError("カードの基本値が無効です")


@dataclass(frozen=True, slots=True)
class CardInstance:
    instance_id: int
    definition: CardDefinition
    owner: Seat
    controller: Seat
    damage: int = 0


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


@dataclass(frozen=True, slots=True)
class Action:
    actor: Seat
    decision: int
    kind: ActionKind

    @property
    def action_id(self) -> str:
        return f"{self.actor}/{self.decision}/{self.kind}"


class EventKind(StrEnum):
    TURN_STARTED = "turn_started"
    CARD_DRAWN = "card_drawn"
    DRAW_OVERFLOW = "draw_overflow"
    FINISHED = "finished"


@dataclass(frozen=True, slots=True)
class Event:
    kind: EventKind
    seat: Seat
    private_card: CardInstance | None = None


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

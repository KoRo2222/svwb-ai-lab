"""研究用ルールセットと裁定依存の検証。"""

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from graphlib import TopologicalSorter
from types import MappingProxyType

from . import battle, choices, transitions, zones
from .effects import Resolution
from .model import CardDefinition


class RuleStatus(StrEnum):
    VERIFIED = "verified"
    IMPLEMENTED = "implemented"
    SPECIFIED = "specified"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class UnsupportedRulesError(ValueError):
    def __init__(self, reasons: tuple[tuple[str, RuleStatus], ...]) -> None:
        self.reasons = reasons
        detail = ", ".join(f"{rule_id}={status}" for rule_id, status in reasons)
        super().__init__(f"実行条件を満たさない裁定があります（{detail}）")


@dataclass(frozen=True, slots=True)
class RuleRequirement:
    rule_id: str
    status: RuleStatus
    dependencies: frozenset[str] = frozenset()
    revision: str | None = None


@dataclass(frozen=True, slots=True)
class Ruleset:
    """検証エンジンと正式ルール参照プロファイルの設定値。"""

    ruleset_id: str
    revision: str
    factions: frozenset[str]
    deck_size: int
    copy_limit: int
    opening_hand_size: int
    hand_limit: int
    starting_health: int
    resource_cap: int
    requirements: tuple[RuleRequirement, ...] = ()
    opening_rules: frozenset[str] = frozenset()
    match_rules: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not self.ruleset_id or not self.revision or not self.factions:
            raise ValueError("ルールセットの識別情報とクラスが必要です")
        if min(self.deck_size, self.copy_limit, self.starting_health) <= 0:
            raise ValueError("デッキ枚数、同名上限、体力は正の値が必要です")
        if not 0 <= self.opening_hand_size <= min(self.deck_size, self.hand_limit):
            raise ValueError("初期手札の枚数が無効です")
        if self.resource_cap < 0:
            raise ValueError("資源上限が無効です")
        graph = {entry.rule_id: entry.dependencies for entry in self.requirements}
        if len(graph) != len(self.requirements):
            raise ValueError("裁定IDが重複しています")
        tuple(TopologicalSorter(graph).static_order())

    def has_implementation(self, rule_id: str) -> bool:
        return callable(_IMPLEMENTATIONS.get((self.ruleset_id, self.revision, rule_id)))

    def rule_failures(self, roots: frozenset[str]) -> tuple[tuple[str, RuleStatus], ...]:
        index = {entry.rule_id: entry for entry in self.requirements}
        failures: dict[str, RuleStatus] = {}
        pending = set(roots)
        visited: set[str] = set()
        while pending:
            rule_id = pending.pop()
            if rule_id in visited:
                continue
            visited.add(rule_id)
            entry = index.get(rule_id)
            if entry is None:
                failures[rule_id] = RuleStatus.UNKNOWN
                continue
            if entry.revision is not None and entry.revision != self.revision:
                failures[rule_id] = RuleStatus.UNSUPPORTED
            elif entry.status != RuleStatus.VERIFIED:
                failures[rule_id] = entry.status
            elif not self.has_implementation(rule_id):
                failures[rule_id] = RuleStatus.UNSUPPORTED
            pending.update(entry.dependencies - visited)
        return tuple(sorted(failures.items()))

    def require(self, roots: frozenset[str]) -> None:
        failures = self.rule_failures(roots)
        if failures:
            raise UnsupportedRulesError(failures)


@dataclass(frozen=True, slots=True)
class Deck:
    faction: str
    card_ids: tuple[str, ...]


def validate_deck(
    ruleset: Ruleset, catalog: tuple[CardDefinition, ...], deck: Deck
) -> tuple[CardDefinition, ...]:
    """カタログから定義を解決し、デッキの構築条件を検証する。"""
    if deck.faction not in ruleset.factions:
        raise ValueError("未知のデッキクラスです")
    if len(deck.card_ids) != ruleset.deck_size:
        raise ValueError(f"デッキは{ruleset.deck_size}枚が必要です")
    by_id = {card.card_id: card for card in catalog}
    if len(by_id) != len(catalog):
        raise ValueError("カタログのカードIDが重複しています")
    groups: dict[str, str] = {}
    for definition in catalog:
        if groups.setdefault(definition.name, definition.copy_group) != definition.copy_group:
            raise ValueError(f"同名グループが一致しません（{definition.name}）")

    cards: list[CardDefinition] = []
    counts: Counter[str] = Counter()
    for card_id in deck.card_ids:
        card = by_id.get(card_id)
        if card is None:
            raise ValueError(f"未知のカードです（{card_id}）")
        if card.token or card.faction not in (None, deck.faction):
            raise ValueError(f"デッキに編成できないカードです（{card_id}）")
        counts[card.copy_group] += 1
        if counts[card.copy_group] > ruleset.copy_limit:
            raise ValueError(f"同名上限を超えています（{card.copy_group}）")
        cards.append(card)
    return tuple(cards)


# カタログから独立した、対象版の個別処理の実行登録。
_BASIC_TRANSITIONS: Mapping[str, Callable[..., object]] = MappingProxyType(
    {
        "R01.01": validate_deck,
        "R01.02": validate_deck,
        "R01.03": validate_deck,
        "R01.04": validate_deck,
        "R02.01": transitions.deal_opening,
        "R02.02": transitions.submit_mulligan,
        "R02.03": transitions.exchange_mulligan,
        "R03.01": transitions.other_seat,
        "R03.02": transitions.draw_one,
        "R03.03": transitions.refresh_pp,
        "R03.04": transitions.activate_extra_pp,
        "R03.05": transitions.activate_extra_pp,
        "R03.06": transitions.cancel_extra_pp,
        "R04.01": transitions.draw_one,
        "R04.02": battle.play_actions,
        "R04.03": Resolution.destroy_followers,
        "R04.04": Resolution._summon,
        "R04.05": battle.apply_battle_action,
        "R05.01": battle.apply_battle_action,
        "R05.02": battle.play_actions,
        "R06.01": battle.attack_actions,
        "R06.02": battle.apply_battle_action,
        "R06.03": battle.attack_actions,
        "R06.04": battle.apply_battle_action,
        "R07.01": battle.assign_evolution_points,
        "R07.02": battle.apply_battle_action,
        "R07.03": battle.apply_battle_action,
        "R07.04": battle.evolution_actions,
        "R07.05": Resolution.damage_follower,
        "R07.06": battle.apply_battle_action,
        "R07.07": battle.evolution_actions,
        "R08.01": transitions.leader_health_outcome,
        "R08.02": transitions.empty_draw_outcome,
        "R08.03": Resolution.damage_leaders,
        "R08.04": transitions.close_turn,
        "R08.05": transitions.concede,
        "R09.01": battle.attack_actions,
        "R09.02": battle.attack_actions,
        "R09.03": choices.enemy_followers,
        "R09.04": Resolution.damage_follower,
        "R10.01": battle.apply_battle_action,
        "R10.02": battle.resolve_turn_abilities,
        "R10.03": battle.apply_battle_action,
        "R15.01": Resolution._transform,
        "R15.02": zones.resolve_direct_summon,
        "R16.01": Resolution.resolve,
        "R16.05": battle._attack_windows,
    }
)
_IMPLEMENTATIONS: Mapping[tuple[str, str, str], Callable[..., object]] = MappingProxyType(
    {
        ("wb-constructed", "20261209-r1", rule_id): handler
        for rule_id, handler in _BASIC_TRANSITIONS.items()
    }
)

"""参照を先に解決し、不変のエンジン定義と検証情報を作る。"""

from dataclasses import asdict, dataclass, replace
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
from typing import Any, Literal

from pydantic import Field

from ..engine.model import (
    Ability,
    CardDefinition,
    CardKind,
    Effect,
    EffectTarget,
    Selection,
    Trigger,
)
from ..engine.profiles import official_profile
from .dependencies import closure, dependencies
from .schema import (
    AbilitySpec,
    CardSpec,
    Follower,
    Identifier,
    Note,
    Number,
    Pack,
    Positive,
    Spell,
    StrictModel,
    canonical,
    parse_pack,
)

COMPILER_VERSION = "1"
MAX_REFERENCE_DEPTH = 16


@dataclass(frozen=True, slots=True)
class CompiledPack:
    pack: Pack
    definitions: tuple[CardDefinition, ...]
    content_hash: str

    def by_id(self, card_id: str) -> CardDefinition:
        for card in self.definitions:
            if card.card_id == card_id:
                return card
        raise ValueError("カタログに指定カードがありません")


def normalize(pack: Pack) -> dict[str, Any]:
    result = pack.model_dump(mode="json")
    result["cards"].sort(key=lambda item: item["id"])
    for item in result["cards"]:
        for key in ("keywords", "required_mechanics"):
            if item.get(key) is not None:
                item[key].sort()
    return result


def _order(pack: Pack) -> tuple[str, ...]:
    rules = official_profile().ruleset
    if (pack.ruleset_id, pack.ruleset_revision) != (rules.ruleset_id, rules.revision):
        raise ValueError("対象ルールIDまたは版が一致しません")
    index = {card.id: card for card in pack.cards}
    if len(index) != len(pack.cards):
        raise ValueError("カードIDの重複または複数リビジョンの混在です")
    groups: dict[str, str] = {}
    graph: dict[str, set[str]] = {}
    for card in pack.cards:
        if card.class_id != "neutral" and card.class_id not in rules.factions:
            raise ValueError(f"{card.id} 未定義のクラスです")
        if groups.setdefault(card.name, card.copy_group) != card.copy_group:
            raise ValueError(f"{card.id} 同名グループが不一致です")
        if isinstance(card, Follower) and len(set(card.keywords)) != len(card.keywords):
            raise ValueError(f"{card.id} キーワードが重複しています")
        graph[card.id] = set()
        for ability in card.abilities:
            if ability.target_count > official_profile().field_limit:
                raise ValueError(f"{card.id} 対象数が場の上限を超えています")
            if ability.requires_evolution is not None and not isinstance(card, Follower):
                raise ValueError(f"{card.id} 進化段階の条件にはフォロワーが必要です")
            for operation in ability.effects:
                if operation.target == EffectTarget.SOURCE_FOLLOWER and (
                    not isinstance(card, Follower) or ability.trigger == Trigger.LAST_WORDS
                ):
                    raise ValueError(f"{card.id} 場に発生元フォロワーが存在しません")
                if (
                    operation.selection
                    and operation.selection.maximum > official_profile().field_limit
                ):
                    raise ValueError(f"{card.id} 追加選択数が場の上限を超えています")
                ref = operation.card
                if ref is not None:
                    target = index.get(ref.id)
                    if (
                        target is None
                        or target.revision != ref.revision
                        or target.token != ref.token
                    ):
                        raise ValueError(
                            f"{card.id} 参照先ID・リビジョン・トークン区分の不一致です"
                        )
                    graph[card.id].add(ref.id)
    try:
        order = tuple(TopologicalSorter(graph).static_order())
    except CycleError as error:
        raise ValueError("カード定義が循環参照しています") from error
    depth: dict[str, int] = {}
    for key in order:
        depth[key] = 1 + max((depth[child] for child in graph[key]), default=0)
        if depth[key] > MAX_REFERENCE_DEPTH:
            raise ValueError("カード参照の深さが検証上限を超えています")
    return order


def _compile_ability(spec: AbilitySpec, index: dict[str, CardDefinition]) -> Ability:
    effects = tuple(
        Effect(
            item.op,
            item.amount,
            item.target,
            Selection(item.selection.minimum, item.selection.maximum) if item.selection else None,
            index[item.card.id] if item.card else None,
        )
        for item in spec.effects
    )
    return Ability(
        spec.trigger,
        effects,
        spec.target_count,
        spec.leader_health_at_most,
        spec.requires_evolution,
    )


def _compile_card(
    spec: CardSpec, index: dict[str, CardDefinition], private: bool
) -> CardDefinition:
    card = CardDefinition(
        spec.id,
        str(spec.revision),
        spec.name,
        spec.copy_group,
        None if spec.class_id == "neutral" else spec.class_id,
        spec.cost,
        spec.attack if isinstance(spec, Follower) else 0,
        spec.health if isinstance(spec, Follower) else 0,
        token=spec.token,
        kind=CardKind(spec.type),
        keywords=frozenset(spec.keywords) if isinstance(spec, Follower) else frozenset(),
        abilities=tuple(_compile_ability(item, index) for item in spec.abilities),
        direct_summon_turn=None if isinstance(spec, Spell) else spec.direct_summon_turn,
    )
    required = dependencies(card, private)
    if spec.required_mechanics is not None:
        declared = set(spec.required_mechanics)
        if len(declared) != len(spec.required_mechanics) or not required <= declared:
            raise ValueError("宣言裁定に重複または導出した依存裁定の不足があります")
        required = closure(declared)
    return replace(card, required_rules=required)


def compile_pack(pack: Pack) -> CompiledPack:
    order = _order(pack)
    index = {card.id: card for card in pack.cards}
    compiled: dict[str, CardDefinition] = {}
    for key in order:
        try:
            compiled[key] = _compile_card(index[key], compiled, pack.visibility == "private")
        except ValueError as error:
            raise ValueError(f"{key} {error}") from error
    return CompiledPack(
        pack,
        tuple(compiled[key] for key in sorted(index)),
        sha256(canonical(normalize(pack))).hexdigest(),
    )


class CardPatch(StrictModel):
    catalog_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    card_id: Identifier
    revision: Positive
    field: Literal["attack", "health", "cost"]
    old: Number
    new: Number
    reason: Note

    def apply(self, base: CompiledPack) -> CompiledPack:
        data = normalize(base.pack)
        if (
            sha256(canonical(data)).hexdigest() != self.catalog_hash
            or base.content_hash != self.catalog_hash
        ):
            raise ValueError("パッチ基準ハッシュが不一致です")
        for card in data["cards"]:
            if card["id"] == self.card_id:
                if (
                    card["revision"] != self.revision
                    or card.get(self.field) != self.old
                    or self.old == self.new
                ):
                    raise ValueError("変更元の版・値または変更先が不正です")
                card[self.field] = self.new
                card["revision"] += 1
                data["pack_version"] += 1
                for source in data["cards"]:
                    for ability in source["abilities"]:
                        for operation in ability["effects"]:
                            ref = operation["card"]
                            if ref and ref["id"] == self.card_id:
                                raise ValueError("参照元も改版した新パックを用意してください")
                return compile_pack(parse_pack(canonical(data)))
        raise ValueError("パッチ対象が存在しません")


def describe(card: CardDefinition) -> dict[str, object]:
    """参照を再帰展開せず、実際のコンパイル結果を記録する。"""
    abilities = []
    for ability in card.abilities:
        effects = []
        for effect in ability.effects:
            ref = effect.card
            effects.append(
                {
                    "kind": effect.kind,
                    "amount": effect.amount,
                    "target": effect.target,
                    "selection": asdict(effect.selection) if effect.selection else None,
                    "card": {"id": ref.card_id, "revision": ref.revision, "token": ref.token}
                    if ref
                    else None,
                }
            )
        abilities.append(
            {
                "trigger": ability.trigger,
                "target_count": ability.target_count,
                "leader_health_at_most": ability.leader_health_at_most,
                "requires_evolution": ability.requires_evolution,
                "effects": effects,
            }
        )
    return {
        "kind": card.kind,
        "cost": card.cost,
        "attack": card.attack,
        "health": card.health,
        "class_id": card.faction or "neutral",
        "token": card.token,
        "keywords": sorted(card.keywords),
        "direct_summon_turn": card.direct_summon_turn,
        "abilities": abilities,
    }

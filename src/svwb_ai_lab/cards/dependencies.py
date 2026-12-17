"""能力から裁定の必要集合を導出する。未登録の対応は承認しない。"""

from ..engine.model import (
    Ability,
    CardDefinition,
    CardKind,
    EffectKind,
    EffectTarget,
    Evolution,
    Keyword,
    Trigger,
)
from ..engine.profiles import official_profile

_KIND = {
    CardKind.FOLLOWER: ("R04.02", "R04.03", "R06.01", "R06.02"),
    CardKind.SPELL: ("R04.05",),
    CardKind.AMULET: ("R04.02", "R06.03"),
}
_KEYWORD = {
    Keyword.WARD: ("R09.02",),
    Keyword.INTIMIDATE: ("R09.02",),
    Keyword.RUSH: ("R09.01",),
    Keyword.STORM: ("R09.01",),
    Keyword.BANE: ("R06.02", "R07.05"),
    Keyword.DRAIN: ("R06.02", "R09.90"),
    Keyword.STEALTH: ("R09.02", "R09.91"),
    Keyword.BARRIER: ("R09.04", "R16.90"),
    Keyword.AURA: ("R09.03",),
}
_TRIGGER = {
    Trigger.SPELL: ("R04.05",),
    Trigger.FANFARE: ("R10.01",),
    Trigger.LAST_WORDS: ("R10.01", "R16.90"),
    Trigger.TURN_START: ("R16.92",),
    Trigger.TURN_END: ("R10.02", "R16.90"),
    Trigger.ATTACK: ("R06.04", "R06.91", "R16.90"),
    Trigger.CLASH: ("R06.04", "R06.91", "R16.90"),
    Trigger.EVOLVE: ("R10.03", "R16.90"),
    Trigger.SUPER_EVOLVE: ("R10.03", "R16.90"),
}
_EFFECT = {
    EffectKind.DAMAGE: ("R09.04",),
    EffectKind.HEAL: ("R08.01",),
    EffectKind.DRAW: ("R04.01", "R08.02"),
    EffectKind.DESTROY: ("R04.03", "R07.05", "R10.01"),
    EffectKind.BANISH: ("R10.01",),
    EffectKind.SUMMON: ("R04.04", "R10.01"),
    EffectKind.TRANSFORM: ("R15.01", "R15.90"),
    EffectKind.GRANT_BARRIER: ("R09.04", "R09.92", "R16.90"),
}
_TARGET = {
    EffectTarget.CHOSEN_FOLLOWER: ("R05.02", "R09.03"),
    EffectTarget.RANDOM_ENEMY_FOLLOWER: ("R09.03",),
    EffectTarget.ATTACK_OPPONENT: ("R06.04", "R06.91"),
    EffectTarget.SOURCE_FOLLOWER: ("R04.02",),
    EffectTarget.BOTH_LEADERS: ("R08.03", "R16.90"),
    EffectTarget.OWN_LEADER: (),
    EffectTarget.ENEMY_LEADER: ("R08.01",),
    EffectTarget.OWN_BOARD: ("R04.02",),
}


def _ability_rules(ability: Ability) -> set[str]:
    rules = {"R16.01", *_TRIGGER[ability.trigger]}
    if ability.leader_health_at_most is not None:
        rules.add("R08.01")
    if ability.requires_evolution is not None:
        rules.add("R07.04")
        if ability.requires_evolution == Evolution.SUPER:
            rules.add("R07.03")
    if len(ability.effects) > 1:
        rules.add("R16.90")
        if any(
            effect.selection is None
            and effect.target
            in (
                EffectTarget.CHOSEN_FOLLOWER,
                EffectTarget.SOURCE_FOLLOWER,
                EffectTarget.ATTACK_OPPONENT,
            )
            for effect in ability.effects[1:]
        ):
            rules.add("R16.91")
    for effect in ability.effects:
        rules.update(_EFFECT[effect.kind], _TARGET[effect.target])
        if effect.kind == EffectKind.DAMAGE and effect.target == EffectTarget.OWN_LEADER:
            rules.add("R08.01")
        if effect.selection:
            rules.add("R05.90")
        if effect.card:
            rules.update(effect.card.required_rules)
        if effect.kind == EffectKind.DAMAGE and effect.target in (
            EffectTarget.CHOSEN_FOLLOWER,
            EffectTarget.RANDOM_ENEMY_FOLLOWER,
            EffectTarget.SOURCE_FOLLOWER,
            EffectTarget.ATTACK_OPPONENT,
        ):
            rules.update(("R04.03", "R07.05", "R10.01", "R16.90"))
        if ability.trigger in (Trigger.ATTACK, Trigger.CLASH):
            rules.update(("R07.06", "R08.90"))
            if effect.kind in (EffectKind.GRANT_BARRIER, EffectKind.DAMAGE):
                rules.add("R16.05")
    return rules


def closure(roots: set[str]) -> frozenset[str]:
    entries = {
        entry.rule_id: entry.dependencies for entry in official_profile().ruleset.requirements
    }
    pending = list(roots)
    result = set(roots)
    while pending:
        for dependency in entries.get(pending.pop(), frozenset()):
            if dependency not in result:
                result.add(dependency)
                pending.append(dependency)
    return frozenset(result)


def dependencies(card: CardDefinition, private: bool) -> frozenset[str]:
    rules = {"R01.02", "R01.03", "R01.04", "R05.01", *_KIND[card.kind]}
    if private:
        # 実カードの形式・施行日の裏付けは別途必要。
        rules.update(("R01.05", "R01.06", "R01.90"))
    if card.direct_summon_turn:
        rules.update(("R15.02", "R15.91", "R16.92"))
    for keyword in card.keywords:
        rules.update(_KEYWORD[keyword])
    if len(card.abilities) > 1:
        rules.add("R16.90")
    if sum(ability.needs_target for ability in card.abilities) > 1:
        rules.add("R05.90")
    for ability in card.abilities:
        rules.update(_ability_rules(ability))
    return closure(rules)

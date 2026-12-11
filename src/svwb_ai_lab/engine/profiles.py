"""正式対戦の開始条件を照会するための版付き参照データ。"""

from collections import Counter
from csv import DictReader
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from json import dumps
from typing import NoReturn

from .battle import BattleRules
from .rules import RuleRequirement, Ruleset, RuleStatus, UnsupportedRulesError

OFFICIAL_RULESET_ID = "wb-constructed"
OFFICIAL_REVISION = "20261209-r1"
LEDGER_RESOURCE = f"{OFFICIAL_RULESET_ID}-{OFFICIAL_REVISION}.csv"
_MATCH_RULES = frozenset(
    {
        "R01.01",
        "R01.02",
        "R01.03",
        "R01.04",
        "R02.01",
        "R02.02",
        "R02.03",
        "R02.90",
        "R02.91",
        "R03.01",
        "R03.02",
        "R03.03",
        "R03.04",
        "R03.05",
        "R03.06",
        "R03.91",
        "R04.01",
        "R04.02",
        "R04.03",
        "R05.01",
        "R06.01",
        "R06.02",
        "R06.90",
        "R07.01",
        "R07.02",
        "R07.03",
        "R07.04",
        "R07.05",
        "R07.06",
        "R07.07",
        "R07.90",
        "R08.01",
        "R08.02",
        "R08.04",
        "R08.05",
        "R08.90",
    }
)


class MatchUnavailableError(ValueError):
    """指定プロファイルまたは用途では対戦を開始できない。"""


@dataclass(frozen=True, slots=True)
class OfficialProfile:
    ruleset: Ruleset
    field_limit: int
    initial_ep: int
    initial_sep: int
    turn_limit: int

    @property
    def battle_rules(self) -> BattleRules:
        return BattleRules(self.field_limit, self.initial_ep, self.initial_sep, (5, 4), (7, 6))

    def require_start(self, card_rules: frozenset[str] = frozenset()) -> NoReturn:
        if self != official_profile():
            raise MatchUnavailableError("正式プロファイルが未登録か、版が一致しません")
        self.ruleset.require(self.ruleset.match_rules | card_rules)
        raise MatchUnavailableError("正式開始処理または承認済みカタログがありません")


@cache
def official_profile() -> OfficialProfile:
    requirements = []
    resource = files(__package__).joinpath(LEDGER_RESOURCE)
    with resource.open(encoding="utf-8") as stream:
        for row in DictReader(stream, strict=True):
            if row["revision"] != OFFICIAL_REVISION:
                raise MatchUnavailableError("裁定と正式プロファイルの版が一致しません")
            rule_id = row["rule_id"]
            requirements.append(
                RuleRequirement(
                    rule_id,
                    RuleStatus(row["status"]),
                    frozenset(row["depends_on"].split()),
                    row["revision"],
                )
            )

    return OfficialProfile(
        Ruleset(
            ruleset_id=OFFICIAL_RULESET_ID,
            revision=OFFICIAL_REVISION,
            factions=frozenset(
                {
                    "forestcraft",
                    "swordcraft",
                    "runecraft",
                    "dragoncraft",
                    "abysscraft",
                    "havencraft",
                    "portalcraft",
                }
            ),
            deck_size=40,
            copy_limit=3,
            opening_hand_size=4,
            hand_limit=9,
            starting_health=20,
            resource_cap=10,
            requirements=tuple(requirements),
            match_rules=_MATCH_RULES,
        ),
        field_limit=5,
        initial_ep=2,
        initial_sep=2,
        turn_limit=40,
    )


def official_report() -> str:
    profile = official_profile()
    rules = profile.ruleset
    counts = Counter(entry.status for entry in rules.requirements)
    bindings = {
        entry.rule_id for entry in rules.requirements if rules.has_implementation(entry.rule_id)
    }
    try:
        profile.require_start()
    except UnsupportedRulesError as error:
        blockers = dict(error.reasons)
        reason = "mandatory_rulings_unavailable"
    except MatchUnavailableError as error:
        blockers = {}
        reason = str(error)
    return dumps(
        {
            "profile": "official_reference",
            "ruleset_id": rules.ruleset_id,
            "revision": rules.revision,
            "settings": {
                "deck_size": rules.deck_size,
                "copy_limit": rules.copy_limit,
                "classes": sorted(rules.factions),
                "neutral_cards_allowed": True,
                "opening_hand_size": rules.opening_hand_size,
                "hand_limit": rules.hand_limit,
                "field_limit": profile.field_limit,
                "starting_health": rules.starting_health,
                "pp_cap": rules.resource_cap,
                "initial_ep": profile.initial_ep,
                "initial_sep": profile.initial_sep,
                "evolve_turns": profile.battle_rules.evolve_turns,
                "super_evolve_turns": profile.battle_rules.super_evolve_turns,
                "turn_limit": profile.turn_limit,
            },
            "coverage": {
                "total": len(rules.requirements),
                **{status: counts[status] for status in RuleStatus},
                "implementation_bindings": len(bindings),
            },
            "unresolved": {
                entry.rule_id: entry.status
                for entry in rules.requirements
                if entry.status in (RuleStatus.UNKNOWN, RuleStatus.UNSUPPORTED)
            },
            "unimplemented": sorted({entry.rule_id for entry in rules.requirements} - bindings),
            "start": {"allowed": False, "reason": reason, "mandatory_blockers": blockers},
            "message": "正式対戦は開始できません。必須裁定と開始経路を確認してください。",
        },
        ensure_ascii=False,
        indent=2,
    )

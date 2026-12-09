import csv
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from svwb_ai_lab.engine.core import GameEngine
from svwb_ai_lab.engine.model import CardDefinition, MatchPurpose
from svwb_ai_lab.engine.profiles import MatchUnavailableError, official_profile
from svwb_ai_lab.engine.rules import (
    Deck,
    RuleRequirement,
    Ruleset,
    RuleStatus,
    UnsupportedRulesError,
)

PROFILE = official_profile()
DECK = Deck("swordcraft", ("probe",))
DECKS = (DECK, DECK)


def test_reference_data_matches_versioned_ledger() -> None:
    ledger = Path(__file__).resolve().parents[2] / "docs/rulings/wb-constructed-20261209-r1.csv"
    with ledger.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    rules = PROFILE.ruleset
    assert rules.requirements == tuple(
        RuleRequirement(
            row["rule_id"],
            RuleStatus(row["status"]),
            frozenset(row["depends_on"].split()),
            rules.revision,
        )
        for row in rows
    )
    assert rules.match_rules == {row["rule_id"] for row in rows if row["sample_required"] == "yes"}


def test_official_profile_pins_documented_parameters() -> None:
    rules = PROFILE.ruleset
    assert rules.deck_size == 40 and rules.copy_limit == 3
    assert rules.opening_hand_size == 4 and rules.hand_limit == 9
    assert len(rules.factions) == 7
    assert rules.resource_cap == 10 and rules.starting_health == 20
    assert PROFILE.field_limit == 5
    assert PROFILE.initial_ep == PROFILE.initial_sep == 2


@pytest.mark.parametrize(
    "purpose", [MatchPurpose.OFFICIAL, MatchPurpose.TRAINING, MatchPurpose.EVALUATION]
)
def test_fixture_cannot_start_non_fixture_matches(purpose: MatchPurpose) -> None:
    rules = Ruleset("trial", "1", frozenset({"swordcraft"}), 1, 1, 0, 1, 1, 1)
    with pytest.raises(MatchUnavailableError, match="この用途の対戦は開始できません"):
        GameEngine(rules, ()).new_game(DECKS, seed=1, purpose=purpose)


@pytest.mark.parametrize("opening_only", [False, True])
def test_official_match_rejects_before_rng_deal_or_mulligan_skip(opening_only: bool) -> None:
    engine = GameEngine(PROFILE, ())
    with (
        patch("svwb_ai_lab.engine.transitions.Random", side_effect=AssertionError("RNG reached")),
        pytest.raises(UnsupportedRulesError) as error,
    ):
        if opening_only:
            engine.prepare_opening(DECKS, seed=1)
        else:
            engine.new_game(DECKS, seed=1)
    assert {"R02.90", "R02.91", "R03.91"} <= dict(error.value.reasons).keys()


def test_cannot_start_fixture_with_reserved_official_identity() -> None:
    with pytest.raises(MatchUnavailableError, match="予約済みの正式ルールID"):
        GameEngine(PROFILE.ruleset, ()).new_game(DECKS, seed=1)


def test_modified_official_profile_version_is_rejected() -> None:
    profile = replace(PROFILE, ruleset=replace(PROFILE.ruleset, revision="other"))
    with pytest.raises(MatchUnavailableError, match="版が一致しません"):
        GameEngine(profile, ()).new_game(DECKS, seed=1)


def test_missing_mandatory_ruling_is_detected_independently_of_ledger() -> None:
    rules = PROFILE.ruleset
    entries = tuple(entry for entry in rules.requirements if entry.rule_id != "R01.01")
    profile = replace(PROFILE, ruleset=replace(rules, requirements=entries))
    with (
        patch("svwb_ai_lab.engine.profiles.official_profile", return_value=profile),
        pytest.raises(UnsupportedRulesError) as error,
    ):
        GameEngine(profile, ()).new_game(DECKS, seed=1)
    assert dict(error.value.reasons)["R01.01"] == RuleStatus.UNKNOWN


def test_card_dependency_is_checked_at_official_start() -> None:
    card = CardDefinition(
        "probe",
        "1",
        "Probe",
        "probe",
        None,
        1,
        1,
        1,
        required_rules=frozenset({"unknown-card-effect"}),
    )
    with pytest.raises(UnsupportedRulesError, match="unknown-card-effect=unknown"):
        GameEngine(PROFILE, (card,)).new_game(DECKS, seed=1)


def test_official_unsupported_ruling_blocks_even_when_a_binding_exists() -> None:
    rules = PROFILE.ruleset
    entries = tuple(
        replace(entry, status=RuleStatus.UNSUPPORTED) if entry.rule_id == "R01.01" else entry
        for entry in rules.requirements
    )
    profile = replace(PROFILE, ruleset=replace(rules, requirements=entries))

    def handler() -> None:
        pass

    with (
        patch("svwb_ai_lab.engine.profiles.official_profile", return_value=profile),
        patch(
            "svwb_ai_lab.engine.rules._IMPLEMENTATIONS",
            {(rules.ruleset_id, rules.revision, "R01.01"): handler},
        ),
        pytest.raises(UnsupportedRulesError) as error,
    ):
        GameEngine(profile, ()).new_game(DECKS, seed=1)
    assert dict(error.value.reasons)["R01.01"] == RuleStatus.UNSUPPORTED


def test_declared_verified_requires_an_executable_binding_for_same_revision() -> None:
    entry = RuleRequirement("probe", RuleStatus.VERIFIED, revision="1")
    rules = Ruleset("trial", "1", frozenset({"swordcraft"}), 1, 1, 0, 1, 1, 1, (entry,))
    roots = frozenset({"probe"})
    with pytest.raises(UnsupportedRulesError, match="probe=unsupported"):
        rules.require(roots)

    def handler() -> None:
        pass

    bindings = {("trial", "1", "probe"): handler, ("trial", "other", "probe"): handler}
    with patch("svwb_ai_lab.engine.rules._IMPLEMENTATIONS", bindings):
        rules.require(roots)
        with pytest.raises(UnsupportedRulesError, match="probe=unsupported"):
            replace(rules, revision="other").require(roots)

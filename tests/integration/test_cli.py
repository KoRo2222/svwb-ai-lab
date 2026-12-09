import subprocess
from importlib.metadata import version
from json import loads

import pytest


def test_installed_cli_displays_help() -> None:
    result = subprocess.run(["svlab", "--help"], capture_output=True, text=True, check=True)

    assert "usage: svlab" in result.stdout
    assert "--version" in result.stdout
    assert not result.stderr


def test_installed_cli_displays_version() -> None:
    result = subprocess.run(["svlab", "--version"], capture_output=True, text=True, check=True)

    assert result.stdout.strip() == f"svlab {version('svwb-ai-lab')}"
    assert not result.stderr


def test_installed_cli_without_arguments_displays_help() -> None:
    result = subprocess.run(["svlab"], capture_output=True, text=True, check=True)

    assert "usage: svlab" in result.stdout
    assert not result.stderr


def test_engine_preview_returns_only_the_requested_seat_view() -> None:
    result = subprocess.run(
        ["svlab", "engine-preview", "--seed", "7", "--seat", "1", "--start-turn"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = loads(result.stdout)
    assert data["profile"] == "fixture"
    assert data["fixture"] == "orchard-research"
    assert data["observation"]["seat"] == 1
    assert data["observation"]["players"][0]["hand_count"] == 2
    assert data["observation"]["actions"][0]["action_id"] == "1/1/end_turn"
    assert "instance_id" not in result.stdout and "rng_state" not in result.stdout
    assert not result.stderr


def test_rules_status_reports_official_profile_and_blockers() -> None:
    result = subprocess.run(["svlab", "rules-status"], capture_output=True, text=True, check=True)
    data = loads(result.stdout)
    assert data["profile"] == "official_reference"
    assert data["settings"]["deck_size"] == 40 and data["settings"]["opening_hand_size"] == 4
    assert data["coverage"]["implementation_bindings"] == data["coverage"]["verified"] == 18
    assert data["start"]["allowed"] is False
    assert data["start"]["mandatory_blockers"]["R02.90"] == "unknown"
    assert "R02.90" in data["unresolved"]
    assert "R06.01" in data["unimplemented"]
    assert "R01.01" not in data["unimplemented"]
    assert not result.stderr


@pytest.mark.parametrize(
    ("scenario", "key", "expected"),
    [
        ("opening", "hand", 4),
        ("mulligan", "returned", 1),
        ("pp", "extra_pp_uses", 1),
        ("turn", "player", 5),
        ("turn-limit", "outcome", "both_lose"),
    ],
)
def test_rule_preview_reports_isolated_component(
    scenario: str, key: str, expected: int | str
) -> None:
    result = subprocess.run(
        ["svlab", "rule-preview", scenario], capture_output=True, text=True, check=True
    )
    data = loads(result.stdout)
    assert data["profile"] == "component_fixture"
    assert data["revision"] == "20261209-r1"
    assert not result.stderr
    value = data[key]
    if scenario == "opening":
        value = len(value)
    elif scenario == "turn":
        value = value["hand_count"]
    elif scenario == "turn-limit":
        value = value["kind"]
    assert value == expected

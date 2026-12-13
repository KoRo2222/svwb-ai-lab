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
    assert data["coverage"]["implementation_bindings"] == 47
    assert data["coverage"]["verified"] == 42
    assert data["start"]["allowed"] is False
    assert data["start"]["mandatory_blockers"]["R02.90"] == "unknown"
    assert "R02.90" in data["unresolved"]
    assert data["start"]["mandatory_blockers"]["R07.06"] == "implemented"
    assert "R06.90" in data["unimplemented"]
    assert "R06.01" not in data["unimplemented"]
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


@pytest.mark.parametrize(
    ("scenario", "action", "event"),
    [
        ("play", "play", "card_played"),
        ("combat", "attack", "destroyed"),
        ("leader", "attack", "damage"),
        ("evolve", "evolve", "evolved"),
        ("super-evolve", "super_evolve", "super_evolved"),
        ("keyword", "attack", "attacked"),
        ("effect", "play", "effect_resolved"),
    ],
)
def test_battle_preview_runs_shared_transitions(scenario: str, action: str, event: str) -> None:
    result = subprocess.run(
        ["svlab", "battle-preview", scenario], capture_output=True, text=True, check=True
    )
    report = loads(result.stdout)
    assert report["profile"] == "component_fixture"
    assert report["action"]["kind"] == action
    assert report["after"]["decision"] == report["before"]["decision"] + 1
    assert event in {entry["kind"] for entry in report["events"]}
    assert all(entry["message"] for entry in report["events"])
    assert "instance_id" not in result.stdout and "rng_state" not in result.stdout
    assert not result.stderr


def test_battle_preview_summarizes_private_choice_in_japanese() -> None:
    result = subprocess.run(
        ["svlab", "battle-preview", "extra-choice", "--format", "summary"],
        capture_output=True,
        text=True,
        check=True,
    )
    for label in (
        "正式対戦は開始していません",
        "追加選択中",
        "席1",
        "合法行動",
        "ドロー",
        "効果の解決",
    ):
        assert label in result.stdout
    assert "instance_id" not in result.stdout and "rng_state" not in result.stdout


def test_battle_preview_waiting_is_distinct_from_success_and_keeps_snapshot() -> None:
    result = subprocess.run(
        ["svlab", "battle-preview", "all"], capture_output=True, text=True, check=True
    )
    rows = loads(result.stdout)
    assert len(rows) == 24
    assert {row["scenario"]: row["rule_id"] for row in rows if row["status"] == "waiting"} == {
        "super-lethal": "R08.90",
        "post-attack": "R06.90",
        "transform-loss": "R16.91",
        "barrier-overlap": "R16.90",
    }
    assert sum(row["status"] == "passed" for row in rows) == 20
    stopped = subprocess.run(
        ["svlab", "battle-preview", "super-lethal"], capture_output=True, text=True, check=True
    )
    report = loads(stopped.stdout)
    assert report["before"] == report["after"] and report["events"] == []


def test_direct_summon_preview_shows_deck_to_board_without_making_up_an_action() -> None:
    result = subprocess.run(
        ["svlab", "battle-preview", "direct-summon"], capture_output=True, text=True, check=True
    )
    report = loads(result.stdout)
    before, after = report["before"]["players"][0], report["after"]["players"][0]
    assert report["action"] is None
    assert after["deck_count"] == before["deck_count"] - 1
    assert len(after["board"]) == len(before["board"]) + 1
    assert after["resource"] == before["resource"] and after["hand_count"] == before["hand_count"]
    assert [event["kind"] for event in report["events"]] == ["direct_summoned"]
    assert "instance_id" not in result.stdout and "rng_state" not in result.stdout


def test_battle_preview_unexpected_failure_reports_nonzero_and_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from svwb_ai_lab.engine import battle_preview_display
    from svwb_ai_lab.engine.battle_preview import BattlePreview, run_battle_preview
    from svwb_ai_lab.engine.effects import BattleUnsupportedError

    def simulate_failure(scenario: str, seed: int) -> BattlePreview:
        if scenario == "super-lethal":
            raise BattleUnsupportedError("R16.90", "異なる停止理由")
        return run_battle_preview(scenario, seed)

    monkeypatch.setattr(battle_preview_display, "run_battle_preview", simulate_failure)
    raw, code = battle_preview_display.render_battle_preview("all", 7, summary=False)
    assert code == 1
    failed = [row for row in loads(raw) if row["status"] == "failed"]
    assert len(failed) == 1 and failed[0]["scenario"] == "super-lethal"
    assert "R16.90" in failed[0]["detail"]
    raw, code = battle_preview_display.render_battle_preview("super-lethal", 7, summary=False)
    assert code == 1 and loads(raw)["status"] == "failed"

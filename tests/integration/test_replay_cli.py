"""別プロセス・形式・破損・書き込み失敗を含む再生試験。"""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from svwb_ai_lab.replay.codec import MAX_BYTES, load, save
from svwb_ai_lab.replay.runner import Config, Mismatch, record, verify


def cli(*args: str, code: int = 0, hash_seed: str = "123") -> dict[str, Any]:
    proc = subprocess.run(
        ["svlab", "replay", *args, "--format", "json"],
        env={**os.environ, "PYTHONHASHSEED": hash_seed},
        capture_output=True,
        check=False,
    )
    assert proc.returncode == code and not proc.stderr, proc.stderr
    return dict(json.loads(proc.stdout))


def test_process_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    path = Path("runs/検証.json")
    file = ["--file", str(path)]
    out = cli("record", "--fixture", "choice", *file)
    assert out["attempts"] == 12 and out["commits"] == 10
    assert cli("verify", *file, hash_seed="999")["status"] == "matched"
    assert len(cli("inspect", *file, "--view", "public")["rows"]) == 10
    assert cli("inspect", *file, "--view", "research", "--step", "2")["rows"][0]["number"] == 2
    doc = load(path)
    doc["steps"][2]["action_id"] = doc["steps"][1]["action_id"]
    save(path, doc)
    diff = cli("verify", *file, code=2)
    assert diff["step"] == 3 and diff["field"] == "step.action_id"
    assert "step" not in cli("inspect", *file, code=2)


def test_batch_checks_seeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    data = cli("batch", "--fixture", "choice", "--count", "3")
    assert [row["seed"] for row in data["runs"]] == [7, 8, 9]
    assert data["bytes"] > 0 and not list(Path("runs").iterdir())


@pytest.mark.parametrize(
    "key",
    [
        "schema",
        "engine",
        "transition_version",
        "revision",
        "ruleset",
        "rules_hash",
        "fixture_hash",
        "initial",
        "rng",
        "policy",
    ],
)
def test_header_versions(key: str) -> None:
    doc = record(Config()).document
    doc["header"][key] = True if key == "schema" else "bad"
    with pytest.raises(Mismatch) as error:
        verify(doc)
    assert error.value.step == 0 and error.value.field == f"header.{key}"


@pytest.mark.parametrize(
    "key", ["id", "version", "compiler", "content_hash", "review_hash", "revisions", "patches"]
)
def test_catalog_is_bound(key: str) -> None:
    doc = record(Config()).document
    del doc["header"]["catalog"][key]
    with pytest.raises(Mismatch, match=key):
        verify(doc)


@pytest.mark.parametrize(
    "key", ["number", "before", "after", "events", "action", "rule", "committed", "action_id"]
)
def test_first_different_step(key: str) -> None:
    doc = record(Config()).document
    doc["steps"][2][key] = "bad"
    doc["steps"][-1]["after"] = "bad"
    with pytest.raises(Mismatch) as error:
        verify(doc)
    assert error.value.step == 3 and key in error.value.field


def test_missing_step_and_altered_outcome() -> None:
    doc = record(Config()).document
    del doc["steps"][4]
    with pytest.raises(Mismatch) as error:
        verify(doc)
    assert error.value.step == 5
    doc = record(Config("lethal")).document
    doc["final"]["outcome"]["kind"] = "draw"
    with pytest.raises(Mismatch, match="final.outcome.kind"):
        verify(doc)


def test_catalog_missing_or_changed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = record(Config()).document
    source = Path("data/sample/workshop.json")
    pack = json.loads(source.read_bytes())
    monkeypatch.chdir(tmp_path)
    with pytest.raises(Mismatch, match="header.catalog"):
        verify(doc)
    source.parent.mkdir(parents=True)
    pack["cards"][0]["attack"] += 1
    source.write_text(json.dumps(pack), encoding="utf8")
    with pytest.raises(Mismatch, match="header.catalog"):
        verify(doc)


def test_malformed_and_oversize(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    file = Path("runs/bad.json")
    file.parent.mkdir()
    for text in [
        b'{"steps":[],"steps":[]}',
        b"[]",
        b"\xff",
        b"{",
        b'{"n":NaN}',
        b'{"n":0.5}',
        b" " * (MAX_BYTES + 1),
    ]:
        file.write_bytes(text)
        with pytest.raises(ValueError):
            load(file)
    with pytest.raises(ValueError):
        save(Path("data/sample/oops.json"), {})
    with pytest.raises(ValueError):
        save(Path("runs/../oops.json"), {})


def test_failed_atomic_save_preserves_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    file = Path("runs/replay.json")
    save(file, {"first": True})

    def fail(*args: object) -> None:
        raise OSError

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        save(file, {"second": True})
    assert load(file) == {"first": True} and list(file.parent.iterdir()) == [file]

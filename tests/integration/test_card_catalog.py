"""人の承認操作は一時ディレクトリだけで試験する。"""

import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from svwb_ai_lab.cards import catalog
from svwb_ai_lab.cards.catalog import DEFAULT_DB, active, approve, catalogs, dry_run, review
from svwb_ai_lab.cards.schema import canonical, parse_pack
from svwb_ai_lab.cli import main
from svwb_ai_lab.engine.core import GameEngine
from svwb_ai_lab.engine.profiles import official_profile
from svwb_ai_lab.engine.rules import Deck, UnsupportedRulesError, validate_deck

SAMPLES = Path(__file__).resolve().parents[2] / "data/sample"
FIRST = (SAMPLES / "workshop.json").read_bytes()
LAB = (SAMPLES / "laboratory.json").read_bytes()


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def install(raw: bytes = FIRST) -> str:
    pack = parse_pack(raw)
    proposal = dry_run(pack)
    assert proposal.eligible
    approve(raw, proposal.review_hash, "試験者")
    return proposal.review_hash


def test_read_only_and_rejection_without_db() -> None:
    pending = dry_run(parse_pack(LAB))
    assert not pending.eligible
    with pytest.raises(ValueError, match="一括承認"):
        approve(LAB, pending.review_hash, "試験者")
    with pytest.raises(ValueError, match="承認者"):
        approve(FIRST, dry_run(parse_pack(FIRST)).review_hash, "  ")
    assert catalogs() == [] and active() is None and not DEFAULT_DB.parent.exists()


def test_approved_survey_matches_original_deck_but_start_stays_closed() -> None:
    install((SAMPLES / "survey.json").read_bytes())
    saved = active()
    assert saved and len(saved.checks) == 14
    with (SAMPLES / "m11-survey-deck.csv").open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    for row in rows:
        card = saved.compiled.by_id(row["card_id"])
        assert (card.name, card.faction or "neutral", card.kind) == (
            row["name"],
            row["class_id"],
            row["type"],
        )
        assert (card.cost, card.attack, card.health) == tuple(
            int(row[key]) for key in ("cost", "attack", "health")
        )
    deck = Deck(
        "swordcraft", tuple(row["card_id"] for row in rows for _ in range(int(row["copies"])))
    )
    profile = official_profile()
    cards = saved.compiled.definitions
    assert len(validate_deck(profile.ruleset, cards, deck)) == 40
    with pytest.raises(UnsupportedRulesError) as error:
        GameEngine(profile, cards).new_game((deck, deck), 7)
    assert len(error.value.reasons) == 7


def test_history_and_dry_run_are_atomic() -> None:
    first = install()
    snapshot = DEFAULT_DB.read_bytes()
    assert dry_run(parse_pack(FIRST)).review_hash == first
    item = json.loads(FIRST)
    item["cards"][0]["cost"] = 1
    item["pack_version"] = 2
    raw = canonical(item)
    with pytest.raises(ValueError, match="変更"):
        approve(raw, first, "試験者")
    with pytest.raises(ValueError, match="改版"):
        dry_run(parse_pack(raw))
    with pytest.raises(ValueError, match="改版"):
        approve(raw, review(parse_pack(raw)).review_hash, "試験者")
    with pytest.raises(ValueError):
        approve(b"{", first, "試験者")
    assert DEFAULT_DB.read_bytes() == snapshot
    item["cards"][0]["revision"] = 2
    next_raw = canonical(item)
    second = install(next_raw)
    assert first != second
    current = active()
    assert current and current.compiled.by_id("smith").cost == 1
    assert [entry.active for entry in catalogs()] == [False, True]
    assert install() == first
    assert [entry.active for entry in catalogs()] == [True, False]


def test_late_sql_failure_rolls_back_active_and_revision_history() -> None:
    first = install()
    with closing(sqlite3.connect(DEFAULT_DB)) as db, db:
        db.execute("""CREATE TRIGGER fail BEFORE INSERT ON catalogs BEGIN
                      SELECT RAISE(ABORT, '試験用の中断'); END""")
    item = json.loads(FIRST)
    item["pack_version"] = 2
    item["cards"][0]["revision"] = 2
    with pytest.raises(sqlite3.IntegrityError):
        install(canonical(item))
    assert len(catalogs()) == 1
    current = active()
    assert current and current.review_hash == first
    with closing(sqlite3.connect(DEFAULT_DB)) as db:
        assert db.execute("SELECT count(*) FROM revisions WHERE revision=2").fetchone() == (0,)


@pytest.mark.parametrize("column", ["raw", "content", "evidence", "review", "version"])
def test_storage_tampering_fails_closed(column: str) -> None:
    install()
    raw = canonical(json.loads(FIRST) | {"usage_terms": "変更"})
    with closing(sqlite3.connect(DEFAULT_DB)) as db, db:
        db.execute(f"UPDATE catalogs SET {column}=?", (raw if column == "raw" else 2,))
    with pytest.raises(ValueError):
        active()


def test_version_collision_and_compiler_change(monkeypatch: pytest.MonkeyPatch) -> None:
    first = install()
    changed = canonical(json.loads(FIRST) | {"source_note": "別の出典"})
    with pytest.raises(ValueError, match="上書き"):
        approve(changed, review(parse_pack(changed)).review_hash, "試験者")
    monkeypatch.setattr(catalog, "COMPILER_VERSION", "2")
    with pytest.raises(ValueError, match="再検証"):
        active()
    with pytest.raises(ValueError, match="変更"):
        approve(FIRST, first, "試験者")


def test_cli_review_and_approval(capsys: pytest.CaptureFixture[str]) -> None:
    def command(*args: str, code: int = 0) -> dict[str, Any]:
        assert main(["cards", *args, "--format", "json"]) == code
        return dict(json.loads(capsys.readouterr().out))

    path = Path("pack.json")
    file = ["--file", str(path)]
    path.write_bytes(b"{")
    assert command("validate", *file, code=1)["status"] == "rejected"
    assert "properties" in command("schema")
    path.write_bytes(FIRST)
    assert command("validate", *file)["status"] == "structured"
    proposal = command("import", "--dry-run", *file)
    assert proposal["status"] == "tested" and len(proposal["diff"]["added"]) == 5
    assert not DEFAULT_DB.exists()
    auth = ["--reviewer", "試験者", "--review-hash", proposal["review_hash"]]
    assert command("approve", *file, *auth)["status"] == "approved"
    assert command("list")["catalogs"][0]["active"]
    path.write_bytes(LAB)
    saved = DEFAULT_DB.read_bytes()
    held = command("import", "--dry-run", *file)
    assert held["status"] == "held" and not held["eligible"]
    rows = {row["card_id"]: row for row in held["cards"]}
    assert rows["drain"]["blocked"]["R09.90"] == "unknown"
    assert rows["assemble"]["abilities"][0]["effects"][0]["card"]["id"] == "doll"
    assert command("approve", *file, *auth, code=1)["status"] == "rejected"
    result = command("preview", *file, "--card", "idea")
    assert result["profile"] == "component_fixture" and len(result["steps"]) == 2
    assert main(["cards", "preview", *file, "--card", "assemble"]) == 0
    summary = capsys.readouterr().out
    assert "正式対戦は開始していません" in summary and "生成して場に出す" in summary
    assert DEFAULT_DB.read_bytes() == saved

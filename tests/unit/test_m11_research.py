import csv
import re
from collections import Counter
from datetime import date
from graphlib import TopologicalSorter
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / "docs/rulings/wb-constructed-20261209-r1.csv"


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def test_rulings_link_to_categories_evidence_and_case_specs() -> None:
    index = {row["rule_id"]: row for row in read_rows(ROOT / "docs/rule_coverage.csv")}
    rows = read_rows(LEDGER)
    ids = [row["rule_id"] for row in rows]
    assert len(set(ids)) == len(ids)
    assert {f"R{i:02d}" for i in range(1, 9)} <= {key.split(".")[0] for key in ids}
    for row in rows:
        key = row["rule_id"]
        assert None not in row and all(value is not None for value in row.values()), key
        assert re.fullmatch(r"R[0-9]{2}\.[0-9]{2}", key)
        assert LEDGER.name in index[key.split(".")[0]]["notes"]
        url = urlsplit(row["source_url"])
        assert url.scheme == "https" and url.hostname == "shadowverse-wb.com", key
        assert row["source_section"].strip()
        assert row["milestone"] in {"M1.2", "M1.3", "M1.4", "M1.6"}, key
        checked = date.fromisoformat(row["checked_date"])
        assert checked >= date(2026, 12, 9) and checked.isoformat() == row["checked_date"]
        assert row["status"] in {
            "specified",
            "implemented",
            "verified",
            "unknown",
            "unsupported",
        }, key
        if row["status"] == "unknown":
            assert row["open_question"].strip()
            for field in (
                "expected_behavior",
                "positive_id",
                "negative_id",
                "positive_case",
                "negative_case",
            ):
                assert not row[field], (key, field)
        else:
            assert row["expected_behavior"].strip() and not row["open_question"], key
            assert row["positive_id"] == f"{key}.P" and row["negative_id"] == f"{key}.N"
            assert row["positive_case"].strip() and row["negative_case"].strip()
            assert row["positive_case"] != row["negative_case"]


def test_sample_dependency_closure_and_acyclic_references() -> None:
    rows = read_rows(LEDGER)
    required = {row["rule_id"] for row in rows if row["sample_required"] == "yes"}
    graph = {row["rule_id"]: set(row["depends_on"].split()) for row in rows}
    assert required
    assert all(row["sample_required"] in {"yes", "no"} for row in rows)
    for key, dependencies in graph.items():
        assert dependencies <= graph.keys(), key
        if key in required:
            assert dependencies <= required, key
    assert set(TopologicalSorter(graph).static_order()) == graph.keys()


def test_original_sample_meets_documented_construction_constraints() -> None:
    rows = read_rows(ROOT / "data/sample/m11-survey-deck.csv")
    assert len({row["card_id"] for row in rows}) == len(rows) == 14
    assert {row["class_id"] for row in rows} == {"neutral", "swordcraft"}
    copies_by_name: Counter[str] = Counter()
    for row in rows:
        assert row["type"] == "follower" and row["name"].strip()
        assert int(row["cost"]) >= 0 and int(row["attack"]) >= 0 and int(row["health"]) > 0
        assert int(row["copies"]) > 0
        copies_by_name[row["name"]] += int(row["copies"])
    assert copies_by_name.total() == 40
    assert max(copies_by_name.values()) <= 3

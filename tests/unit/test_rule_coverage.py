import csv
from datetime import date
from pathlib import Path

RULE_COVERAGE = Path(__file__).resolve().parents[2] / "docs" / "rule_coverage.csv"
FIELDS = (
    "rule_id",
    "feature",
    "scope",
    "status",
    "source_url",
    "checked_date",
    "expected_behavior",
    "test_ids",
    "notes",
)
STATUSES = {"unknown", "specified", "implemented", "verified", "unsupported"}


def test_rule_coverage_has_unique_ids_and_valid_statuses() -> None:
    with RULE_COVERAGE.open(encoding="utf-8-sig", newline="") as ledger:
        reader = csv.DictReader(ledger)
        assert reader.fieldnames == list(FIELDS)
        rows = list(reader)

    rule_ids = [row["rule_id"] for row in rows]
    assert len(rule_ids) == len(set(rule_ids))
    assert {f"R{number:02d}" for number in range(1, 18)} <= set(rule_ids)

    for row in rows:
        assert all(field in FIELDS and value is not None for field, value in row.items())
        assert row["rule_id"].strip() and row["feature"].strip() and row["scope"].strip()
        assert row["status"] in STATUSES
        if row["status"] == "verified":
            assert row["source_url"].startswith("https://")
            assert date.fromisoformat(row["checked_date"]).isoformat() == row["checked_date"]
            assert row["expected_behavior"].strip()
            assert row["test_ids"].strip()

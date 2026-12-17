"""外部パックと、既存の手書き研究盤面の境界。"""

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from svwb_ai_lab.cards.catalog import review
from svwb_ai_lab.cards.checks import fixture, play, preview
from svwb_ai_lab.cards.compiler import CardPatch, compile_pack
from svwb_ai_lab.cards.schema import MAX_BYTES, Pack, canonical, parse_pack, read_input, read_pack
from svwb_ai_lab.engine import rules
from svwb_ai_lab.engine.battle_preview import _preview_state
from svwb_ai_lab.engine.core import GameEngine
from svwb_ai_lab.engine.model import (
    Ability,
    CardDefinition,
    Effect,
    EffectKind,
    EffectTarget,
    EventKind,
    Keyword,
    Selection,
    Trigger,
)
from svwb_ai_lab.engine.profiles import official_profile
from svwb_ai_lab.engine.rules import Deck, UnsupportedRulesError

SAMPLES = Path(__file__).resolve().parents[2] / "data/sample"
WORKSHOP = SAMPLES / "workshop.json"
LAB = SAMPLES / "laboratory.json"


def data(path: Path = WORKSHOP) -> dict[str, Any]:
    return dict(json.loads(path.read_bytes()))


@pytest.mark.parametrize(
    "bad",
    [
        b"{",
        b'{"id":0,"id":1}',
        b"\xff",
        b"\xef\xbb\xbf{}",
        b'{"cost":NaN}',
        b'{"cost":1e3}',
        rb'{"name":"\ud800"}',
        b"[" * 3000 + b"]" * 3000,
        b" " * (MAX_BYTES + 1),
    ],
    ids=["syntax", "duplicate", "encoding", "bom", "nan", "float", "unicode", "depth", "size"],
)
def test_invalid_input(bad: bytes) -> None:
    with pytest.raises(ValueError):
        parse_pack(bad)


@pytest.mark.parametrize(
    ("index", "update"),
    [
        (0, {"id": "../a"}),
        (0, {"cost": True}),
        (0, {"cost": "2"}),
        (0, {"cost": -1}),
        (0, {"revision": 0}),
        (0, {"revision": False}),
        (0, {"health": 0}),
        (0, {"attack": None}),
        (0, {"token": "false"}),
        (0, {"keywords": ["magic"]}),
        (0, {"keywords": ["rush", "rush"]}),
        (0, {"class_id": "fake"}),
        (0, {"name": "   "}),
        (0, {"status": "approved"}),
        (0, {"required_mechanics": []}),
        (1, {"id": "smith", "revision": 2}),
        (1, {"name": "工房の鍛冶師"}),
        (3, {"attack": 0}),
        (3, {"abilities": []}),
        (4, {"keywords": []}),
        (4, {"health": 0}),
        (4, {"type": "follower"}),
        (4, {"direct_summon_turn": 1, "token": True}),
    ],
)
def test_bad_card(index: int, update: dict[str, object]) -> None:
    item = data()
    item["cards"][index].update(update)
    with pytest.raises(ValueError):
        review(parse_pack(canonical(item)))


@pytest.mark.parametrize(
    "update",
    [
        {"schema_version": True},
        {"schema_version": 2},
        {"schema_version": "1"},
        {"ruleset_revision": "20261209-r2"},
        {"ruleset_id": "fixture"},
        {"effective_date": "2026-02-31"},
        {"pack_version": 0},
        {"approved": True},
        {"cards": []},
        {"usage_terms": ""},
    ],
)
def test_manifest_rejections(update: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        review(parse_pack(canonical(data() | update)))


@pytest.mark.parametrize(
    "change",
    [
        {"op": "exec"},
        {"op": "restore_pp"},
        {"target": "leader"},
        {"target": "source_follower"},
        {"target": "attack_opponent"},
        {"target": "own_board"},
        {"op": "destroy", "target": "own_leader"},
        {"op": "draw"},
        {"op": "summon"},
        {"amount": 0},
        {"amount": True},
        {"selection": {"minimum": 2, "maximum": 1}},
        {"selection": {"minimum": 0, "maximum": 6}},
        {"op": "grant_barrier"},
        {"condition": "1+1"},
        {"card": {"id": "doll", "token": True, "revision": 1}},
    ],
)
def test_operations_rejected(change: dict[str, object]) -> None:
    item = data(LAB)
    item["cards"][0]["abilities"][0]["effects"][0].update(change)
    with pytest.raises(ValueError):
        review(parse_pack(canonical(item)))


@pytest.mark.parametrize(
    "change", [{"revision": 2}, {"token": False}, {"id": "absent"}, {"id": "spark", "token": False}]
)
def test_reference_resolution_rejects(change: dict[str, object]) -> None:
    item = data(LAB)
    item["cards"][1]["abilities"][0]["effects"][0]["card"].update(change)
    with pytest.raises(ValueError):
        review(parse_pack(canonical(item)))


def test_transitive_rules_and_cycle() -> None:
    item = data(LAB)
    cards = item["cards"]
    nested = deepcopy(cards[2])
    nested.update(id="nested", name="人形の部品", keywords=["drain"])
    effect = deepcopy(cards[1]["abilities"][0]["effects"][0])
    effect["card"]["id"] = "nested"
    cards[2]["abilities"] = [{"trigger": "fanfare", "effects": [effect]}]
    cards.append(nested)
    result = review(parse_pack(canonical(item)))
    parent = result.compiled.by_id("assemble")
    assert {"R09.90", "R10.01", "R04.04", "R04.02", "R09.01"} <= parent.required_rules
    assert parent.abilities[0].effects[0].card is result.compiled.by_id("doll")
    assert not result.eligible
    nested["abilities"] = [{"trigger": "fanfare", "effects": cards[1]["abilities"][0]["effects"]}]
    with pytest.raises(ValueError, match="循環"):
        compile_pack(parse_pack(canonical(item)))


def test_reference_depth_limit() -> None:
    item = data(LAB)
    chain = []
    for i in range(17):
        node = deepcopy(item["cards"][2])
        node.update(id=f"doll{i}")
        if i:
            op = deepcopy(item["cards"][1]["abilities"][0]["effects"][0])
            op["card"]["id"] = f"doll{i - 1}"
            node["abilities"] = [{"trigger": "fanfare", "effects": [op]}]
        chain.append(node)
    with pytest.raises(ValueError, match="深さ"):
        compile_pack(parse_pack(canonical(item | {"cards": chain})))


def test_format_and_unknown_dependencies_cannot_be_self_authorized() -> None:
    source = data()
    private = review(parse_pack(canonical(source | {"visibility": "private"})))
    assert all({"R01.05", "R01.06", "R01.90"} <= row.blocked.keys() for row in private.checks)
    original = review(read_pack(WORKSHOP))
    rules = original.compiled.by_id("smith").required_rules
    source["cards"][0]["required_mechanics"] = sorted(rules | {"R99.99"})
    result = review(parse_pack(canonical(source)))
    assert not result.eligible
    assert any(row.blocked == {"R99.99": "unknown"} for row in result.checks)


def test_approved_candidate_cannot_start_match() -> None:
    result = review(read_pack(WORKSHOP))
    assert result.eligible and all(row.tests for row in result.checks)
    engine = GameEngine(official_profile(), result.compiled.definitions)
    deck = Deck("swordcraft", ("smith",) * 40)
    with pytest.raises(UnsupportedRulesError) as error:
        engine.new_game((deck, deck), 7)
    assert set(dict(error.value.reasons)) == {
        "R02.90",
        "R02.91",
        "R03.91",
        "R06.90",
        "R07.06",
        "R07.90",
        "R08.90",
    }


def test_typed_compilation_and_blocked_branches() -> None:
    result = review(read_pack(LAB))
    cards = result.compiled
    assert not result.eligible
    assert cards.by_id("idea").abilities == (
        Ability(
            Trigger.SPELL,
            (
                Effect(EffectKind.DRAW, 1),
                Effect(EffectKind.DAMAGE, 2, EffectTarget.CHOSEN_FOLLOWER, Selection(0, 1)),
            ),
        ),
    )
    assert {"R16.92", "R15.91", "R15.02"} <= cards.by_id("standby").required_rules
    assert cards.by_id("doll").keywords == {Keyword.RUSH}
    assert {"R05.90", "R09.03", "R05.02", "R10.01"} <= cards.by_id("idea").required_rules
    assert {"R10.02", "R08.01", "R07.04", "R16.90"} <= cards.by_id("dusk").required_rules
    assert {"R06.04", "R09.92", "R16.05"} <= cards.by_id("guard").required_rules
    assert cards.by_id("standby").direct_summon_turn == 7
    assert {"R15.01", "R15.90"} <= cards.by_id("soften").required_rules
    assert not any(row.tests for row in result.checks)


@pytest.mark.parametrize("trigger", ["evolve", "super_evolve", "clash", "last_words", "turn_start"])
def test_other_triggers(trigger: str) -> None:
    item = data()
    item["cards"][0]["abilities"] = [
        {
            "trigger": trigger,
            "effects": [{"op": "banish", "amount": 1, "target": "random_enemy_follower"}],
        }
    ]
    result = review(parse_pack(canonical(item)))
    assert result.compiled.by_id("smith").abilities[0].trigger == Trigger(trigger)
    assert not result.eligible


@pytest.mark.parametrize(("scenario", "card_id"), [("play", "smith"), ("effect", "spark")])
def test_json_equivalent_to_existing_python_card(scenario: str, card_id: str) -> None:
    engine, state = _preview_state(scenario, 11)
    player, rival = state.players
    original = player.hand[0]
    compiled = compile_pack(read_pack(WORKSHOP if card_id == "smith" else LAB)).by_id(card_id)
    # 既存fixtureにはない裁定メタデータのみ、両経路でそろえる。
    handwritten = replace(original.definition, required_rules=compiled.required_rules)
    assert handwritten == compiled

    def run(card: CardDefinition) -> object:
        current = replace(player, hand=(replace(original, definition=card),))
        return play(engine, replace(state, players=(current, rival)))

    assert run(handwritten) == run(compiled)


def test_random_effect_matches_python_and_consumes_rng() -> None:
    item = data(LAB)
    item["cards"][0]["abilities"][0]["effects"][0]["target"] = "random_enemy_follower"
    json_card = compile_pack(parse_pack(canonical(item))).by_id("spark")
    _, state = _preview_state("effect", 5)
    python_card = replace(
        state.players[0].hand[0].definition,
        abilities=(
            Ability(
                Trigger.SPELL, (Effect(EffectKind.DAMAGE, 2, EffectTarget.RANDOM_ENEMY_FOLLOWER),)
            ),
        ),
        required_rules=json_card.required_rules,
    )
    expected = play(*fixture(python_card, 5))
    engine, before = fixture(json_card, 5)
    actual = play(engine, before)
    assert actual.state == expected.state and actual.events == expected.events
    assert before.rng_state != actual.state.rng_state == expected.state.rng_state


def test_preview_generated_token_and_choice() -> None:
    pack = compile_pack(read_pack(LAB))
    result = preview(pack, "assemble", 7)
    assert [e.kind for e in result.events].count(EventKind.SUMMONED) == 2
    assert [card.card_id for card in result.after.players[0].board] == ["doll", "doll"]
    idea = preview(pack, "idea", 7)
    assert len(idea.choices) == 1 and idea.after.players[0].resource == 9
    assert idea == preview(pack, "idea", 7)
    assert preview(pack, "soften", 7).after.players[1].board[0].card_id == "doll"
    with pytest.raises(ValueError):
        preview(pack, "doll", 7)


def test_hash_normalization_and_effect_order() -> None:
    item = data(LAB)
    item["cards"][2]["keywords"] = ["rush", "ward"]
    base = review(parse_pack(json.dumps(item, indent=1).encode()))
    item["cards"][2]["keywords"].reverse()
    item["cards"].reverse()
    same = review(parse_pack(canonical(item)))
    assert (base.compiled.content_hash, base.review_hash) == (
        same.compiled.content_hash,
        same.review_hash,
    )
    item["cards"][-6]["abilities"][0]["effects"].reverse()
    changed = review(parse_pack(canonical(item)))
    assert changed.compiled.content_hash != base.compiled.content_hash
    assert changed.review_hash != base.review_hash


def test_patch_requires_exact_base_and_does_not_mutate() -> None:
    pack = compile_pack(read_pack(WORKSHOP))
    patch = CardPatch(
        catalog_hash=pack.content_hash,
        card_id="smith",
        revision=1,
        field="cost",
        old=2,
        new=1,
        reason="費用の比較",
    )
    changed = patch.apply(pack)
    assert changed.pack.pack_version == 2 and changed.by_id("smith").revision == "2"
    assert pack.by_id("smith").cost == 2 and changed.by_id("smith").cost == 1
    assert changed.content_hash != pack.content_hash
    for update in ({"old": 3}, {"revision": 2}, {"catalog_hash": "a" * 64}):
        with pytest.raises(ValueError):
            patch.model_copy(update=update).apply(pack)


def test_schema_and_path_guards() -> None:
    schema = Pack.model_json_schema()
    assert schema["additionalProperties"] is False
    assert {"Follower", "Spell", "Amulet"} <= schema["$defs"].keys()
    with pytest.raises(ValueError):
        read_input(SAMPLES / ".." / "sample" / "workshop.json")


def test_missing_executable_binding_cannot_be_approved(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rules, "_IMPLEMENTATIONS", {})
    result = review(read_pack(WORKSHOP))
    assert not result.eligible
    assert all(row.blocked["R05.01"] == "unsupported" for row in result.checks)


def test_partial_child_is_checked_during_individual_summon() -> None:
    item = data(LAB)
    item["cards"][2]["keywords"] = ["drain"]
    pack = compile_pack(parse_pack(canonical(item)))
    with pytest.raises(UnsupportedRulesError) as error:
        preview(pack, "assemble", 7)
    assert "R09.90" in dict(error.value.reasons)


def test_keyword_without_ledger_cannot_be_approved() -> None:
    item = data()
    item["cards"][0]["keywords"] = ["bane"]
    result = review(parse_pack(canonical(item)))
    assert not result.eligible
    assert any("必殺" in check.reason and not check.tests for check in result.checks)


def test_invalid_patch_to_referenced_token_is_rejected() -> None:
    pack = compile_pack(read_pack(LAB))
    patch = CardPatch(
        catalog_hash=pack.content_hash,
        card_id="doll",
        revision=1,
        field="health",
        old=2,
        new=3,
        reason="参照先の変更",
    )
    with pytest.raises(ValueError, match="参照元"):
        patch.apply(pack)

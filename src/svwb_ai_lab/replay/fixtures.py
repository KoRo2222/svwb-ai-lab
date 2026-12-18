"""個別検証専用の開始盤面。正式対戦・承認DB・外部の指定パスは使わない。"""

from dataclasses import replace
from pathlib import Path
from random import Random
from typing import cast

from ..cards.catalog import review
from ..cards.compiler import COMPILER_VERSION
from ..cards.schema import read_pack
from ..engine.core import GameEngine
from ..engine.model import (
    Ability,
    CardDefinition,
    CardInstance,
    CardKind,
    Effect,
    EffectKind,
    EffectTarget,
    GameState,
    Phase,
    PlayerState,
    RandomState,
    Seat,
    Selection,
    Trigger,
)
from ..engine.profiles import official_profile
from ..engine.rules import Ruleset
from .codec import Document, digest

_PACKS = {
    "workshop": "c100f39c3026c4b39b080217c107c1abffab112d5dd5e50890c7de545202a1c9",
    "survey": "854be76f1fdee0766c5cd1ce352e66dd4464e52501347ad11846260bd11cf919",
}
FIXTURES = (*_PACKS, "choice", "choice-wait", "chain", "lethal", "blocked", "empty-draw")


def _sample(name: str) -> tuple[dict[str, CardDefinition], Document]:
    result = review(read_pack(Path("data/sample") / f"{name}.json"))
    compiled = result.compiled
    pack = compiled.pack
    if (
        pack.visibility != "sample"
        or pack.pack_id != name
        or not result.eligible
        or compiled.content_hash != _PACKS[name]
    ):
        raise ValueError("自作検証パックの版・内容または承認候補条件が一致しません")
    return {c.card_id: c for c in compiled.definitions}, {
        "id": name,
        "version": pack.pack_version,
        "schema": pack.schema_version,
        "compiler": COMPILER_VERSION,
        "content_hash": compiled.content_hash,
        "review_hash": result.review_hash,
        "scope": "tested_fixture_only",
    }


def _probe(name: str) -> dict[str, CardDefinition]:
    """M1.3の正負ケースと同型の合成入力。カードパックとして登録しない。"""
    unit = CardDefinition("block", "1", "試験用の木片", "block", None, 1, 1, 2)
    draw = Effect(EffectKind.DRAW, 1)
    hit = Effect(EffectKind.DAMAGE, 2, EffectTarget.CHOSEN_FOLLOWER)
    random_hit = Effect(EffectKind.DAMAGE, 1, EffectTarget.RANDOM_ENEMY_FOLLOWER)
    required = replace(hit, selection=Selection(1, 1))
    optional = replace(hit, selection=Selection(0, 1))
    effects: tuple[Effect, ...] = (hit,)
    if name == "choice":
        effects = (draw, random_hit, required, optional)
    if name == "choice-wait":
        effects = (draw, random_hit, required, hit, hit)
    spell = CardDefinition(
        "probe",
        "1",
        "連鎖の試験",
        "probe",
        None,
        1,
        0,
        0,
        kind=CardKind.SPELL,
        abilities=(Ability(Trigger.SPELL, effects),),
    )
    cards = {"block": unit, "probe": spell}
    if name in ("choice", "choice-wait"):
        cards["draft"] = replace(unit, card_id="draft", copy_group="draft", name="工房の見習い")
    if name == "chain":
        for key, label, effect in (
            ("bell", "合図の鐘", draw),
            ("hammer", "反響の槌", replace(random_hit, amount=2)),
        ):
            cards[key] = replace(
                unit,
                card_id=key,
                copy_group=key,
                name=label,
                abilities=(Ability(Trigger.LAST_WORDS, (effect,)),),
            )
    return cards


def build(name: str, seed: int) -> tuple[GameEngine, GameState, Document]:
    if name not in FIXTURES:
        raise ValueError("登録されていない検証盤面です")
    profile = official_profile()
    ref = profile.ruleset
    rules = Ruleset(
        "replay-fixture",
        "1",
        ref.factions,
        ref.deck_size,
        ref.copy_limit,
        ref.opening_hand_size,
        ref.hand_limit,
        ref.starting_health,
        ref.resource_cap,
    )
    if name in _PACKS:
        cards, manifest = _sample(name)
    else:
        cards = _probe(name)
        manifest = {
            "id": name,
            "version": 1,
            "content_hash": digest(cards),
            "scope": "python_probe",
        }
    manifest["revisions"] = {key: card.revision for key, card in cards.items()}
    manifest["patches"] = []
    serial = 0

    def group(seat: Seat, keys: tuple[str, ...]) -> tuple[CardInstance, ...]:
        nonlocal serial
        result = []
        for key in keys:
            serial += 1
            result.append(CardInstance(serial, cards[key], seat, seat))
        return tuple(result)

    def player(
        seat: Seat, deck: tuple[str, ...], hand: tuple[str, ...], board: tuple[str, ...], turn: int
    ) -> PlayerState:
        return PlayerState(
            "swordcraft",
            ref.starting_health,
            group(seat, deck),
            group(seat, hand),
            group(seat, board),
            resource=turn,
            resource_max=turn,
            turns_taken=turn,
            ep=profile.initial_ep,
            sep=profile.initial_sep,
        )

    deck: tuple[str, ...]
    if name == "workshop":
        deck = ("study", "smith", "runner", "shield", "sign") * 2
        own = player(0, deck, ("smith", "study", "runner"), ("shield",), 3)
        other = player(1, deck[::-1], ("runner", "smith"), ("smith",), 2)
    elif name == "survey":
        pool = tuple(sorted(cards))
        own = replace(
            player(
                0,
                pool,
                ("survey_runner", "survey_mason", "survey_scout", "survey_keeper"),
                ("survey_captain", "survey_watch"),
                5,
            ),
            health=16,
            resource=3,
        )
        other = replace(
            player(1, pool[::-1], pool[:4], ("survey_ferrier", "survey_rider"), 4), health=13
        )
    else:
        deck = ("block",) * 6
        own = player(0, deck, ("probe",), (), 2)
        other = player(1, deck, (), ("block", "block"), 1)
        if name in ("choice", "choice-wait"):
            # 公開のダメージ対象と引いたカードを名前でも区別できるようにする。
            first = replace(own.deck[0], definition=cards["draft"])
            own = replace(own, deck=(first, *own.deck[1:]))
        if name == "empty-draw":
            own = replace(own, hand=())
            other = replace(other, deck=())
        if name == "chain":
            own = replace(
                own, board=tuple(replace(c, entered_turn=2) for c in group(0, ("bell", "bell")))
            )
            other = replace(other, board=group(1, ("hammer",)))
        if name in ("lethal", "blocked"):
            own = replace(own, hand=(), board=group(0, ("block",)))
            other = replace(other, board=(), health=1)
            if name == "blocked":
                own = replace(own, turns_taken=5, board=(replace(own.board[0], attacked_turn=5),))
    state = GameState(
        rules,
        (own, other),
        0,
        Phase.TURN,
        1,
        cast(RandomState, Random(seed).getstate()),
        first_seat=0,
    )
    engine = GameEngine(rules, tuple(cards.values()), profile.battle_rules)
    return engine, state, manifest

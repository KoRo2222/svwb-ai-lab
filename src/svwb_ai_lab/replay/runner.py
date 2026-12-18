"""非公開の行動列の保存と、方策を使わない逐次照合。"""

import re
from dataclasses import dataclass
from importlib.metadata import version
from random import Random
from typing import Any

from ..agents.random_agent import RandomAgent, candidates, derive_seed
from ..engine.core import GameEngine
from ..engine.errors import BattleUnsupportedError
from ..engine.model import Action, ActionKind, Event, GameState, Phase, Seat
from ..engine.profiles import official_profile
from .codec import Document, digest, plain
from .fixtures import FIXTURES, build


@dataclass(frozen=True, slots=True)
class Config:
    fixture: str = "workshop"
    seed: int = 7
    match_id: str = "demo"
    limit: int = 12

    def __post_init__(self) -> None:
        if (
            self.fixture not in FIXTURES
            or type(self.seed) is not int
            or not 0 <= self.seed < 2**63
            or type(self.limit) is not int
            or not 1 <= self.limit <= 256
            or not isinstance(self.match_id, str)
            or not re.fullmatch("[a-zA-Z0-9_-]{1,64}", self.match_id)
        ):
            raise ValueError("検証盤面・seed・試合ID・手数上限を確認してください")


@dataclass(frozen=True, slots=True)
class Commit:
    state: GameState
    events: tuple[Event, ...]


@dataclass(slots=True)
class Result:
    document: Document
    state: GameState
    commits: list[Commit]
    stop: str
    attempts: int
    engine: GameEngine
    actions: list[Action]


class Mismatch(ValueError):
    def __init__(self, step: int, field: str, expected: object, actual: object) -> None:
        self.step = step
        self.field = field
        self.expected = expected
        self.actual = actual
        super().__init__(f"{step}手目 {field} が不一致（記録 {expected} / 再実行 {actual}）")


def _safe(value: object) -> str:
    if isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value):
        return value[:8] + "…"
    if isinstance(value, (int, bool)) and len(str(value)) <= 9:
        return str(value)
    if isinstance(value, str) and re.fullmatch("[a-zA-Z0-9_./-]{1,36}", value):
        return value
    return "非表示"


def _compare(step: int, path: str, expected: Any, actual: Any) -> None:
    if type(expected) is type(actual):
        if isinstance(actual, dict):
            for key, value in actual.items():
                if key not in expected:
                    raise Mismatch(step, path + "." + key, "欠落", "必要")
                _compare(step, path + "." + key, expected[key], value)
            if len(expected) != len(actual):
                raise Mismatch(step, path, "余分な項目", "規定項目のみ")
            return
        if isinstance(actual, list):
            if len(actual) != len(expected):
                raise Mismatch(step, path + ".length", len(expected), len(actual))
            for i, item in enumerate(actual):
                _compare(step, f"{path}[{i}]", expected[i], item)
            return
        if expected == actual:
            return
    if "private_card" in path or "instance_id" in path:
        raise Mismatch(step, path, "非公開", "異なる値")
    raise Mismatch(step, path, _safe(expected), _safe(actual))


def _header(config: Config, state: GameState, manifest: Document) -> Document:
    ref = official_profile()
    return {
        "schema": 1,
        "engine": version("svwb-ai-lab"),
        "transition_version": 1,
        "ruleset": ref.ruleset.ruleset_id,
        "revision": ref.ruleset.revision,
        "rules_hash": digest(ref),
        "catalog": manifest,
        "fixture_hash": digest((config.fixture, _layout(state), ref.battle_rules)),
        "deck_hashes": [digest(player.deck) for player in state.players],
        "config": plain(config),
        "rng": "sha256-v1/python3.12-mt19937",
        "policy": "uniform-no-concede-v1",
        "initial": digest(state),
    }


def _layout(state: GameState) -> Document:
    snapshot: Document = plain(state)
    del snapshot["rng_state"]
    return snapshot


def verify(document: Document) -> Result:
    header = document.get("header")
    steps = document.get("steps")
    if not isinstance(header, dict) or not isinstance(steps, list) or len(steps) > 256:
        raise ValueError("ヘッダーまたは手順の形式・上限が不正です")
    config = header.get("config")
    if not isinstance(config, dict) or set(config) != {"fixture", "seed", "match_id", "limit"}:
        raise ValueError("開始設定が不正です")
    return _execute(Config(**config), document, True)


def record(config: Config, *, capture: bool = True) -> Result:
    return _execute(config, None, capture)


def _execute(config: Config, saved: Document | None, capture: bool) -> Result:
    def stream(role: str) -> int:
        return derive_seed(config.seed, config.match_id, role)

    try:
        engine, state, manifest = build(config.fixture, stream("game"))
    except (OSError, ValueError) as error:
        if saved is not None:
            raise Mismatch(
                0, "header.catalog", "固定した自作パック", "欠落・変更・検証失敗"
            ) from error
        raise
    header = _header(config, state, manifest) if capture else {}
    agents: dict[Seat, RandomAgent] = {}
    if saved is None:
        agents = {0: RandomAgent(Random(stream("seat0"))), 1: RandomAgent(Random(stream("seat1")))}
    else:
        _compare(0, "header", saved["header"], header)
    steps: list[Document] = []
    commits: list[Commit] = []
    actions: list[Action] = []
    current_hash = header.get("initial")
    committed = state
    count = 0
    stop = ""
    rule = None
    blocked = []
    while True:
        if state.outcome is not None:
            stop = "finished"
            break
        actor = state.active
        view = engine.observe(state, actor)
        if view.blocked_actions:
            stop = "ruling"
            blocked = [
                {"id": item.action.action_id, "rule": item.rule_id} for item in view.blocked_actions
            ]
            rule = view.blocked_actions[0].rule_id
            break
        if count == config.limit:
            stop = "limit"
            break
        options = candidates(view)
        if not options:
            stop = "no_candidates"
            break
        count += 1
        previous: Document = {}
        if saved is not None:
            if count > len(saved["steps"]) or not isinstance(saved["steps"][count - 1], dict):
                raise Mismatch(count, "step", "欠落または形式不正", "行動が必要")
            previous = saved["steps"][count - 1]
            _compare(count, "step.number", previous.get("number"), count)
            _compare(count, "step.before", previous.get("before"), current_hash)
            action_id = previous.get("action_id")
            action = next((item for item in options if item.action_id == action_id), None)
            if action is None:
                raise Mismatch(count, "step.action_id", _safe(action_id), "非合法または古い行動ID")
            _compare(count, "step.action", previous.get("action"), plain(action))
        else:
            action = agents[actor].choose(view)
            if action is None or action not in options:
                raise ValueError("エージェントが非合法な行動を返しました")
        events: tuple[Event, ...] = ()
        try:
            if action.kind == ActionKind.END_TURN and not state.players[1 - actor].deck:
                raise BattleUnsupportedError("R03.91", "空ドロー時の更新順序")
            transition = engine.apply(state, action)
            state, events = transition.state, transition.events
            if state.phase != Phase.CHOICE:
                committed = state
                if capture:
                    commits.append(Commit(state, events))
        except BattleUnsupportedError as error:
            stop = "ruling"
            rule = error.rule_id
            state = committed
        if capture:
            actions.append(action)
            row = {
                "number": count,
                "before": current_hash,
                "action_id": action.action_id,
                "action": plain(action),
                "events": plain(events),
                "after": digest(state),
                "rule": rule,
                "committed": state.phase != Phase.CHOICE and not stop,
            }
            if saved is not None:
                _compare(count, "step", previous, row)
            steps.append(row)
            current_hash = row["after"]
        if stop:
            break
    document: Document = {}
    if capture:
        final = {
            "stop": stop,
            "rule": rule,
            "blocked": blocked,
            "outcome": plain(committed.outcome),
            "state": digest(committed),
            "attempts": count,
            "commits": len(commits),
        }
        document = {"header": header, "steps": steps, "final": final}
        document["checksum"] = digest(document)
        if saved is not None:
            if len(saved["steps"]) != count:
                raise Mismatch(count + 1, "steps", "余分な手", "停止済み")
            _compare(count, "final", saved.get("final"), final)
            _compare(count, "checksum", saved.get("checksum"), document["checksum"])
            if set(saved) != set(document):
                raise Mismatch(0, "document", "余分な項目", "規定項目のみ")
    return Result(document, committed, commits, stop, count, engine, actions)

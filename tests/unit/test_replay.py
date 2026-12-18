"""非公開状態、確定境界、記録の差異に対する回帰試験。"""

from dataclasses import replace
from random import Random

import pytest

from svwb_ai_lab.agents.random_agent import RandomAgent, candidates, derive_seed
from svwb_ai_lab.engine.model import (
    ActionKind,
    CardInstance,
    EndReason,
    EventKind,
    Outcome,
    OutcomeKind,
    Phase,
    Seat,
    Target,
)
from svwb_ai_lab.replay.cli import inspect
from svwb_ai_lab.replay.codec import digest
from svwb_ai_lab.replay.fixtures import FIXTURES, build
from svwb_ai_lab.replay.runner import Config, record, verify


@pytest.mark.parametrize("name", FIXTURES)
def test_repeated_agent_and_no_capture(name: str) -> None:
    cfg = Config(name)
    first = record(cfg)
    record(Config("workshop", 23, "another"))
    second = record(cfg)
    assert first.actions == second.actions
    assert first.document == second.document
    silent = record(cfg, capture=False)
    assert silent.document == {} and silent.state == first.state
    assert silent.attempts == first.attempts and silent.stop == first.stop
    assert all(a.kind != ActionKind.CONCEDE for a in first.actions)


@pytest.mark.parametrize("name", FIXTURES)
def test_playback_does_not_call_agent(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    saved = record(Config(name))

    def forbidden(*args: object) -> None:
        raise AssertionError("再生時に方策が呼ばれた")

    monkeypatch.setattr(RandomAgent, "choose", forbidden)
    checked = verify(saved.document)
    assert checked.state == saved.state
    assert checked.commits == saved.commits


def test_streams_are_separate_and_deterministic() -> None:
    keys = {
        derive_seed(7, match, stream)
        for match in ("a", "b")
        for stream in ("game", "seat0", "seat1")
    }
    assert len(keys) == 6
    engine, state = build("workshop", 7)[:2]
    view = engine.observe(state, 0)
    rng = Random(derive_seed(7, "a", "seat0"))
    other = Random(derive_seed(7, "a", "seat1"))
    snapshot = other.getstate()
    agent = RandomAgent(rng)
    control = Random(derive_seed(7, "a", "seat0"))
    assert [agent.choose(view) for _ in range(30)] == [
        control.choice(candidates(view)) for _ in range(30)
    ]
    assert other.getstate() == snapshot and state.rng_state == Random(7).getstate()
    assert agent.choose(replace(view, actions=())) is None
    assert agent.choose(replace(view, phase=Phase.FINISHED)) is None
    assert candidates(view, allow_concede=True) == view.actions


@pytest.mark.parametrize("seat", [0, 1])
def test_two_views_independent_of_opponent_hand_deck_rng_and_ids(seat: Seat) -> None:
    engine, state, _ = build("workshop", 1)
    state = replace(state, active=seat)
    other = state.players[1 - seat]
    hidden = replace(
        other,
        hand=tuple(reversed(other.hand)),
        deck=tuple(reversed(other.deck)),
        board=tuple(replace(card, instance_id=800 + i) for i, card in enumerate(other.board)),
    )
    players = (state.players[0], hidden) if seat == 0 else (hidden, state.players[1])
    changed = replace(state, players=players, rng_state=build("workshop", 13)[1].rng_state)
    assert digest(state) != digest(changed)
    assert engine.observe(state, seat) == engine.observe(changed, seat)
    before = engine.legal_actions(state, seat)
    after = engine.legal_actions(changed, seat)
    assert before == after
    assert [a.action_id for a in before] == [a.action_id for a in after]
    end = next(item for item in before if item.kind == ActionKind.END_TURN)
    events = engine.apply(state, end).events
    altered = engine.apply(changed, end).events
    assert events != altered
    assert engine.observe_events(events, None) == engine.observe_events(altered, None)
    assert engine.observe_events(events, seat) == engine.observe_events(altered, seat)
    assert engine.observe_events(events, seat)[-1].card is None
    assert engine.observe_events(events, 1 if seat == 0 else 0)[-1].card is not None


@pytest.mark.parametrize("owner", [0, 1])
def test_private_choice_is_not_visible_to_other_seat(owner: Seat) -> None:
    engine, state, _ = build("choice", 17)
    if owner == 1:
        own, rival = state.players

        def move(cards: tuple[CardInstance, ...], seat: Seat) -> tuple[CardInstance, ...]:
            return tuple(replace(c, owner=seat, controller=seat) for c in cards)

        state = replace(
            state,
            active=1,
            players=(
                replace(rival, board=move(rival.board, 0), deck=move(rival.deck, 0)),
                replace(own, hand=move(own.hand, 1), deck=move(own.deck, 1)),
            ),
        )
    observer: Seat = 0 if owner == 1 else 1
    snapshot = engine.observe(state, observer)
    action = next(a for a in engine.legal_actions(state, owner) if a.kind == ActionKind.PLAY)
    for _ in range(2):
        paused = engine.apply(state, action)
        assert paused.events == ()
        assert engine.observe(paused.state, observer) == snapshot
        state = paused.state
        action = next(a for a in engine.legal_actions(state, owner) if a.kind == ActionKind.SELECT)
    final = engine.apply(state, action)
    assert final.state.decision == snapshot.decision + 1
    assert engine.observe_events(final.events, None) == engine.observe_events(
        final.events, observer
    )
    assert engine.observe_events(final.events, owner) != engine.observe_events(
        final.events, observer
    )


def test_choice_single_commit_and_private_views() -> None:
    result = record(Config("choice", limit=3))
    assert [a.kind for a in result.actions] == [
        ActionKind.PLAY,
        ActionKind.SELECT,
        ActionKind.SELECT,
    ]
    assert result.actions[1].targets and result.actions[2].targets == ()
    assert len(result.commits) == 1 and result.state.players[0].resource == 1
    assert len(result.state.players[0].deck) == 5
    assert sum(e.kind == EventKind.CARD_DRAWN for e in result.commits[0].events) == 1
    assert result.state.rng_state != build("choice", derive_seed(7, "demo", "game"))[1].rng_state
    rows = result.document["steps"]
    assert rows[0]["events"] == rows[1]["events"] == []
    assert rows[0]["after"] == rows[1]["before"] != rows[1]["after"]
    for viewer in ("public", "0", "1"):
        projected = inspect(result, viewer)
        assert len(projected["rows"]) == 1
        for key in (
            "instance_id",
            "seed",
            "rng_state",
            "choice_step",
            "action_id",
            "hash",
            "attempts",
        ):
            assert key not in str(projected)
        draw = next(e for e in projected["rows"][0]["events"] if e["kind"] == "card_drawn")
        assert (draw["card"] is not None) == (viewer == "0")
        assert ("工房の見習い" in str(projected)) == (viewer == "0")
    assert len(inspect(result, "research")["rows"]) == 3


@pytest.mark.parametrize(
    ("fixture", "limit", "stop"),
    [("choice", 1, "limit"), ("choice", 2, "limit"), ("choice-wait", 4, "ruling")],
)
def test_uncommitted_effects_and_rng_rolled_back(fixture: str, limit: int, stop: str) -> None:
    run = record(Config(fixture, limit=limit))
    assert run.stop == stop and not run.commits
    assert run.document["header"]["initial"] == digest(run.state) == run.document["final"]["state"]
    assert all(not row["events"] and not row["committed"] for row in run.document["steps"])
    if stop == "ruling":
        assert (
            run.actions[-1].kind == ActionKind.SELECT and run.document["final"]["rule"] == "R16.91"
        )
    assert verify(run.document).state == run.state


def test_blocked_choices_do_not_silently_disappear() -> None:
    run = record(Config("blocked"))
    assert run.attempts == 0 and run.stop == "ruling"
    assert run.document["final"]["blocked"][0]["rule"] == "R06.90"
    agent = RandomAgent(Random(1))
    with pytest.raises(ValueError):
        agent.choose(run.engine.observe(run.state, 0))


def test_empty_draw_attempt_records_ruling_without_turn_or_rng_change() -> None:
    run = record(Config("empty-draw"))
    assert run.stop == "ruling" and not run.commits
    row = run.document["steps"][0]
    assert row["action"]["kind"] == "end_turn" and row["rule"] == "R03.91"
    assert row["before"] == row["after"] == digest(run.state)


def test_no_candidates_stops_without_random_draw(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("svwb_ai_lab.engine.core.GameEngine.legal_actions", lambda *args: ())
    result = record(Config("choice"))
    assert result.stop == "no_candidates" and result.attempts == 0 and not result.commits


def test_held_catalog_is_not_a_replay_source() -> None:
    with pytest.raises(ValueError):
        Config("laboratory")


def test_outcomes_chain_and_terminal() -> None:
    chain = record(Config("chain", limit=1))
    events = chain.commits[0].events
    assert [e.kind for e in events].count(EventKind.EFFECT_RESOLVED) == 3
    assert [e.kind for e in events].count(EventKind.DESTROYED) == 2
    terminal = record(Config("lethal"))
    assert terminal.attempts == 1 and terminal.stop == "finished"
    assert terminal.state.outcome == Outcome(OutcomeKind.SEAT_0_WIN, EndReason.LEADER_HEALTH)
    assert digest(Outcome(OutcomeKind.BOTH_LOSE, EndReason.TURN_LIMIT)) != digest(
        Outcome(OutcomeKind.DRAW, EndReason.RULE_RESULT)
    )


def test_state_hash_commits_order_and_continuation() -> None:
    engine, state, _ = build("choice", 17)
    cast = next(a for a in engine.legal_actions(state, 0) if a.kind == ActionKind.PLAY)
    paused = engine.apply(state, cast).state
    c = paused.continuation
    assert c is not None
    assert digest(paused) != digest(replace(paused, continuation=replace(c, events=())))
    assert digest(paused) != digest(replace(paused, continuation=replace(c, effect_index=99)))
    assert digest(paused) != digest(replace(paused, continuation=replace(c, staged=state)))
    assert digest(state) != digest(replace(state, next_instance_id=99))
    p, q = state.players
    assert digest(state) != digest(replace(state, players=(replace(p, deck=p.deck[::-1]), q)))
    assert digest({"a", "b"}) == digest(frozenset(["b", "a"]))


def test_survey_mock_has_three_legal_attack_targets() -> None:
    engine, state, _ = build("survey", 7)
    actions = [
        a for a in engine.observe(state, 0).actions if a.kind == ActionKind.ATTACK and a.source == 0
    ]
    assert {a.target for a in actions} == {Target(1), Target(1, 0), Target(1, 1)}
    assert state.players[0].board[0].definition.card_id == "survey_captain"

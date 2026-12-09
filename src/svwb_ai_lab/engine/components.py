"""対象版の値を使い、個別遷移を検証するための入口。"""

from dataclasses import asdict, replace
from json import dumps

from .core import card_view, player_view
from .model import CardDefinition, GameState, Phase, Seat, Transition
from .profiles import official_profile
from .rules import Deck, RuleStatus, UnsupportedRulesError, validate_deck
from .transitions import (
    activate_extra_pp,
    begin_mulligan,
    begin_nonempty_turn,
    cancel_extra_pp,
    close_turn,
    deal_opening,
    exchange_mulligan,
    other_seat,
    replace_player,
    spend_pp,
    submit_mulligan,
)


def prepare_component_opening(
    catalog: tuple[CardDefinition, ...], decks: tuple[Deck, Deck], seed: int
) -> GameState:
    """承認済みカタログに依存しない配布の検証。開始フェーズを越えない。"""
    rules = official_profile().ruleset
    definitions = (validate_deck(rules, catalog, decks[0]), validate_deck(rules, catalog, decks[1]))
    rules.require(
        frozenset(rule for cards in definitions for card in cards for rule in card.required_rules)
    )
    return deal_opening(rules, (decks[0].faction, decks[1].faction), definitions, seed)


def advance_component_turn(state: GameState, actor: Seat) -> Transition:
    """誘発処理のない検証盤面のターンを交代する。"""
    profile = official_profile()
    if state.ruleset != profile.ruleset:
        raise ValueError("対象版の検証状態を指定してください")
    closed = close_turn(state, actor, profile.turn_limit)
    if isinstance(closed, Transition):
        return closed
    next_seat = other_seat(actor)
    if not closed.players[next_seat].deck:
        raise UnsupportedRulesError((("R03.91", RuleStatus.UNKNOWN),))
    return begin_nonempty_turn(closed, next_seat)


def preview_component(scenario: str, seed: int, seat: Seat) -> str:
    catalog = tuple(
        CardDefinition(f"trial-{i}", "1", f"検証札{i + 1}", f"trial-{i}", None, 1, 1, 1)
        for i in range(14)
    )
    deck = Deck("swordcraft", tuple(card.card_id for card in catalog for _ in range(3))[:40])
    initial = prepare_component_opening(catalog, (deck, deck), seed)
    report: dict[str, object] = {
        "profile": "component_fixture",
        "message": "公式対戦を開始せず、対象版の個別処理を検証します。",
        "scenario": scenario,
        "revision": initial.ruleset.revision,
    }
    if scenario == "opening":
        report.update(
            first_seat=initial.first_seat,
            players=[asdict(player_view(player)) for player in initial.players],
            hand=[asdict(card_view(card)) for card in initial.players[seat].hand],
        )
    elif scenario == "mulligan":
        choosing = begin_mulligan(initial)
        locked = submit_mulligan(submit_mulligan(choosing, seat, (0,)), other_seat(seat), ())
        exchange = exchange_mulligan(locked, seat, (locked.players[seat].deck[0].instance_id,))
        report.update(
            hand=[asdict(card_view(card)) for card in exchange.hand],
            remaining_deck=len(exchange.remaining_deck),
            returned=len(exchange.returned),
            message="交換部分を確認しました。戻した札の山札への配置は R02.90 の確定待ちです。",
        )
    elif scenario == "turn":
        state = begin_nonempty_turn(replace(initial, phase=Phase.TURN), initial.active).state
        transition = advance_component_turn(state, state.active)
        report.update(
            message="手番を交代し、次の席のPPを更新して1枚引きました。",
            active=transition.state.active,
            player=asdict(player_view(transition.state.players[transition.state.active])),
        )
    elif scenario == "turn-limit":
        assert initial.first_seat is not None
        follower = other_seat(initial.first_seat)
        state = replace(initial, active=follower, phase=Phase.TURN)
        state = replace_player(
            state,
            follower,
            replace(state.players[follower], turns_taken=official_profile().turn_limit),
        )
        outcome = advance_component_turn(state, follower).state.outcome
        assert outcome is not None
        report.update(
            message="後攻の上限ターンが終了したため両者敗北です。", outcome=asdict(outcome)
        )
    elif scenario == "pp":
        assert initial.first_seat is not None
        follower = other_seat(initial.first_seat)
        state = replace(initial, active=follower, phase=Phase.TURN)
        state = replace_player(
            state,
            follower,
            replace(state.players[follower], resource=5, resource_max=5, turns_taken=5),
        )
        activated = activate_extra_pp(state, follower)
        cancelled = cancel_extra_pp(activated, follower)
        spent = spend_pp(activated.players[follower], 6)
        report.update(
            remaining_pp=[
                state.players[follower].resource,
                activated.players[follower].resource,
                cancelled.players[follower].resource,
                spent.resource,
            ],
            extra_pp_uses=spent.extra_pp_uses,
        )
    else:
        raise ValueError("個別検証の項目が無効です")
    return dumps(report, ensure_ascii=False, indent=2)

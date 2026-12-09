"""自作検証盤面を進める決定的なエンジン。"""

from dataclasses import dataclass, replace

from .model import (
    Action,
    ActionKind,
    CardDefinition,
    CardInstance,
    CardView,
    Event,
    GameState,
    MatchPurpose,
    Observation,
    ObservedEvent,
    Phase,
    PlayerState,
    PlayerView,
    Seat,
    SimulationStop,
    Transition,
)
from .profiles import OFFICIAL_RULESET_ID, MatchUnavailableError, OfficialProfile
from .rules import Deck, Ruleset, validate_deck
from .transitions import (
    begin_nonempty_turn,
    concede,
    deal_opening,
    empty_draw_outcome,
    finish,
    other_seat,
)


class IllegalActionError(ValueError):
    """現在の合法候補にない行動。"""


def card_view(card: CardInstance) -> CardView:
    definition = card.definition
    return CardView(
        definition.card_id,
        definition.revision,
        definition.name,
        definition.cost,
        definition.attack,
        definition.health - card.damage,
    )


def player_view(player: PlayerState) -> PlayerView:
    return PlayerView(
        player.faction,
        player.health,
        player.resource,
        player.resource_max,
        player.turns_taken,
        len(player.hand),
        len(player.deck),
        len(player.discard),
        tuple(card_view(card) for card in player.board),
    )


@dataclass(frozen=True, slots=True)
class GameEngine:
    ruleset: Ruleset | OfficialProfile
    catalog: tuple[CardDefinition, ...]

    def prepare_opening(self, decks: tuple[Deck, Deck], seed: int) -> GameState:
        """初期手札を配布し、準備の境界で停止する。"""
        ruleset = self._fixture_ruleset(decks)
        if len(decks) != 2:
            raise ValueError("デッキを2つ指定してください")
        if type(seed) is not int:
            raise ValueError("シードは整数を指定してください")
        cards_by_seat = tuple(validate_deck(ruleset, self.catalog, deck) for deck in decks)
        required = ruleset.opening_rules.union(
            *(card.required_rules for cards in cards_by_seat for card in cards)
        )
        ruleset.require(required)

        return deal_opening(
            ruleset,
            (decks[0].faction, decks[1].faction),
            (cards_by_seat[0], cards_by_seat[1]),
            seed,
        )

    def new_game(
        self, decks: tuple[Deck, Deck], seed: int, *, purpose: MatchPurpose = MatchPurpose.FIXTURE
    ) -> Transition:
        """用途を照合してから検証盤面を開始する。"""
        ruleset = self._fixture_ruleset(decks)
        if purpose != MatchPurpose.FIXTURE:
            raise MatchUnavailableError(f"検証盤面でこの用途の対戦は開始できません（{purpose}）")
        ruleset.require(ruleset.match_rules)
        opening = self.prepare_opening(decks, seed)
        return self._start_turn(opening, opening.active)

    def _fixture_ruleset(self, decks: tuple[Deck, Deck]) -> Ruleset:
        if isinstance(self.ruleset, OfficialProfile):
            card_ids = {card_id for deck in decks for card_id in deck.card_ids}
            card_rules = frozenset(
                rule_id
                for card in self.catalog
                if card.card_id in card_ids
                for rule_id in card.required_rules
            )
            self.ruleset.require_start(card_rules)
        if self.ruleset.ruleset_id.casefold() == OFFICIAL_RULESET_ID:
            raise MatchUnavailableError("予約済みの正式ルールIDには正式プロファイルが必要です")
        return self.ruleset

    def legal_actions(self, state: GameState, actor: Seat) -> tuple[Action, ...]:
        self._check_viewpoint(state, actor)
        if state.phase != Phase.TURN:
            return ()
        concede = Action(actor, state.decision, ActionKind.CONCEDE)
        if actor == state.active:
            return (Action(actor, state.decision, ActionKind.END_TURN), concede)
        return (concede,)

    def apply(self, state: GameState, action: Action) -> Transition:
        if action not in self.legal_actions(state, action.actor):
            raise IllegalActionError("現在の決定ではこの行動を選べません")
        if action.kind == ActionKind.CONCEDE:
            return concede(state, action.actor)
        return self._start_turn(state, other_seat(state.active))

    def observe(self, state: GameState, actor: Seat) -> Observation:
        actions = self.legal_actions(state, actor)
        return Observation(
            actor,
            state.active,
            state.phase,
            state.decision,
            (player_view(state.players[0]), player_view(state.players[1])),
            tuple(card_view(card) for card in state.players[actor].hand),
            actions,
            state.outcome,
            state.simulation_stop,
        )

    def interrupt(self, state: GameState, reason: SimulationStop) -> GameState:
        """運用上の停止を対戦結果と別に記録する。"""
        self._check_viewpoint(state, state.active)
        if state.phase in (Phase.FINISHED, Phase.INTERRUPTED):
            raise ValueError("対戦またはシミュレーションはすでに終了しています")
        return replace(
            state, phase=Phase.INTERRUPTED, simulation_stop=reason, mulligan_selections=(None, None)
        )

    def observe_events(self, events: tuple[Event, ...], actor: Seat) -> tuple[ObservedEvent, ...]:
        return tuple(
            ObservedEvent(
                event.kind,
                event.seat,
                card_view(event.private_card)
                if event.seat == actor and event.private_card is not None
                else None,
            )
            for event in events
        )

    def _check_viewpoint(self, state: GameState, actor: Seat) -> None:
        if type(actor) is not int or actor not in (0, 1):
            raise ValueError("座席が無効です")
        if state.ruleset.ruleset_id.casefold() == OFFICIAL_RULESET_ID:
            raise MatchUnavailableError("正式対戦の遷移は利用できません")
        if state.ruleset != self.ruleset:
            raise ValueError("状態のルールセットが一致しません")

    def _start_turn(self, state: GameState, actor: Seat) -> Transition:
        outcome = empty_draw_outcome(state.players[actor], actor)
        if outcome is not None:
            return finish(replace(state, phase=Phase.TURN), outcome, actor)
        return begin_nonempty_turn(replace(state, phase=Phase.TURN), actor)

"""自作検証盤面を進める決定的なエンジン。"""

from dataclasses import dataclass, replace

from .battle import (
    BattleRules,
    apply_battle_action,
    assign_evolution_points,
    blocked_battle_actions,
    legal_battle_actions,
    resolve_turn_abilities,
)
from .choices import action_targets_are_valid, choice_actions
from .effects import BattleUnsupportedError, resume_choice, turn_abilities
from .model import (
    Action,
    ActionKind,
    CardDefinition,
    CardInstance,
    CardKind,
    CardView,
    Event,
    GameState,
    Keyword,
    MatchPurpose,
    Observation,
    ObservedEvent,
    Phase,
    PlayerState,
    PlayerView,
    Seat,
    SimulationStop,
    Transition,
    Trigger,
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
    keywords = definition.keywords - {Keyword.BARRIER}
    if card.has_barrier:
        keywords |= {Keyword.BARRIER}
    return CardView(
        definition.card_id,
        definition.revision,
        definition.name,
        definition.cost,
        card.attack,
        card.health,
        definition.kind,
        tuple(
            sorted(
                keyword
                for keyword in keywords
                if not (card.stealth_lost and keyword == Keyword.STEALTH)
            )
        ),
        card.evolution,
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
        player.ep,
        player.sep,
        player.barrier,
    )


@dataclass(frozen=True, slots=True)
class GameEngine:
    ruleset: Ruleset | OfficialProfile
    catalog: tuple[CardDefinition, ...]
    battle_rules: BattleRules | None = None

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
        if self.battle_rules is None and any(
            card.kind != CardKind.FOLLOWER
            or card.abilities
            or card.keywords
            or card.direct_summon_turn
            for group in cards_by_seat
            for card in group
        ):
            raise ValueError("カード種別・能力を扱うには戦闘検証の設定が必要です")

        opening = deal_opening(
            ruleset,
            (decks[0].faction, decks[1].faction),
            (cards_by_seat[0], cards_by_seat[1]),
            seed,
        )
        if self.battle_rules is not None:
            return assign_evolution_points(opening, self.battle_rules)
        return opening

    def new_game(
        self, decks: tuple[Deck, Deck], seed: int, *, purpose: MatchPurpose = MatchPurpose.FIXTURE
    ) -> Transition:
        """用途を照合してから検証盤面を開始する。"""
        ruleset = self._fixture_ruleset(decks)
        if purpose != MatchPurpose.FIXTURE:
            raise MatchUnavailableError(f"検証盤面でこの用途の対戦は開始できません（{purpose}）")
        ruleset.require(ruleset.match_rules)
        opening = self.prepare_opening(decks, seed)
        if any(
            card.definition.direct_summon_turn is not None
            for player in opening.players
            for card in (*player.hand, *player.deck)
        ):
            raise BattleUnsupportedError(
                "R16.92", "直接召喚の全体順を使う対戦。個別の発動窓のみ対応"
            )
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
        if state.continuation is not None:
            if actor == state.continuation.actor:
                return (
                    *choice_actions(state, actor),
                    Action(
                        actor,
                        state.decision,
                        ActionKind.CONCEDE,
                        choice_step=state.continuation.step,
                    ),
                )
            return (Action(actor, state.decision, ActionKind.CONCEDE),)
        if state.phase != Phase.TURN:
            return ()
        concede = Action(actor, state.decision, ActionKind.CONCEDE)
        if actor == state.active:
            basic = (Action(actor, state.decision, ActionKind.END_TURN), concede)
            if self.battle_rules is not None:
                return (*basic, *legal_battle_actions(state, self.battle_rules, actor))
            return basic
        return (concede,)

    def apply(self, state: GameState, action: Action) -> Transition:
        if (
            type(action.decision) is not int
            or type(action.choice_step) is not int
            or not isinstance(action.kind, ActionKind)
            or not action_targets_are_valid(action)
        ):
            raise IllegalActionError("行動の決定番号、種別、または対象が無効です")
        if self.battle_rules is not None and action.kind in (
            ActionKind.PLAY,
            ActionKind.ATTACK,
            ActionKind.EVOLVE,
            ActionKind.SUPER_EVOLVE,
        ):
            self._check_viewpoint(state, action.actor)
            return apply_battle_action(state, self.battle_rules, action)
        if action not in self.legal_actions(state, action.actor):
            raise IllegalActionError("現在の決定ではこの行動を選べません")
        if action.kind == ActionKind.SELECT:
            return resume_choice(state, action)
        if action.kind == ActionKind.CONCEDE:
            public_state = (
                state
                if state.continuation is None
                else replace(state, phase=Phase.TURN, continuation=None)
            )
            return concede(public_state, action.actor)
        ending = (
            resolve_turn_abilities(state, Trigger.TURN_END, self.battle_rules.field_limit)
            if self.battle_rules
            else None
        )
        if ending is None:
            return self._start_turn(state, other_seat(state.active))
        if ending.state.phase == Phase.FINISHED:
            return ending
        next_turn = self._start_turn(
            replace(ending.state, decision=state.decision), other_seat(state.active)
        )
        return Transition(next_turn.state, (*ending.events, *next_turn.events))

    def observe(self, state: GameState, actor: Seat) -> Observation:
        actions = self.legal_actions(state, actor)
        blocked = (
            blocked_battle_actions(state, self.battle_rules, actor) if self.battle_rules else ()
        )
        phase = state.phase
        visible = state
        if state.continuation is not None:
            if actor == state.continuation.actor:
                visible = state.continuation.staged
            else:
                phase = Phase.TURN
        return Observation(
            actor,
            state.active,
            phase,
            state.decision,
            (player_view(visible.players[0]), player_view(visible.players[1])),
            tuple(card_view(card) for card in visible.players[actor].hand),
            actions,
            state.outcome,
            state.simulation_stop,
            blocked,
        )

    def interrupt(self, state: GameState, reason: SimulationStop) -> GameState:
        """運用上の停止を対戦結果と別に記録する。"""
        self._check_viewpoint(state, state.active)
        if state.phase in (Phase.FINISHED, Phase.INTERRUPTED):
            raise ValueError("対戦またはシミュレーションはすでに終了しています")
        return replace(
            state,
            phase=Phase.INTERRUPTED,
            simulation_stop=reason,
            mulligan_selections=(None, None),
            continuation=None,
        )

    def observe_events(
        self, events: tuple[Event, ...], actor: Seat | None
    ) -> tuple[ObservedEvent, ...]:
        """指定席本人用の投影。None は両席に共通の公開情報だけを返す。"""
        if actor is not None and (type(actor) is not int or actor not in (0, 1)):
            raise ValueError("イベントの観測席が無効です")
        return tuple(
            ObservedEvent(
                event.kind,
                event.seat,
                card_view(card) if card is not None else None,
                event.amount,
                event.target,
                event.amounts,
            )
            for event in events
            for card in (
                event.public_card or (event.private_card if event.seat == actor else None),
            )
        )

    def _check_viewpoint(self, state: GameState, actor: Seat) -> None:
        if type(actor) is not int or actor not in (0, 1):
            raise ValueError("座席が無効です")
        if state.ruleset.ruleset_id.casefold() == OFFICIAL_RULESET_ID:
            raise MatchUnavailableError("正式対戦の遷移は利用できません")
        if state.ruleset != self.ruleset:
            raise ValueError("状態のルールセットが一致しません")

    def _start_turn(self, state: GameState, actor: Seat) -> Transition:
        if self.battle_rules and turn_abilities(state, actor, Trigger.TURN_START):
            raise BattleUnsupportedError("R16.92", "ターン開始誘発と通常ドロー・PP更新の順序")
        outcome = empty_draw_outcome(state.players[actor], actor)
        if outcome is not None:
            return finish(replace(state, phase=Phase.TURN), outcome, actor)
        return begin_nonempty_turn(replace(state, phase=Phase.TURN), actor)

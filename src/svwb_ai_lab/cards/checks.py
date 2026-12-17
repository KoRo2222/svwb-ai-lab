"""自作の個別盤面による実行確認。正式開始やカードの承認とは別に扱う。"""

from dataclasses import dataclass, replace
from random import Random
from typing import cast

from ..engine.battle import attack_actions
from ..engine.battle_preview import BattlePreview
from ..engine.core import GameEngine
from ..engine.model import (
    ActionKind,
    CardDefinition,
    CardInstance,
    CardKind,
    EffectKind,
    EventKind,
    GameState,
    Keyword,
    Observation,
    ObservedEvent,
    Phase,
    PlayerState,
    RandomState,
    Target,
    Transition,
)
from ..engine.profiles import official_profile
from ..engine.rules import Ruleset
from .compiler import CompiledPack


class _CardFixtureRules(Ruleset):
    """個別盤面でも参照先の生成・変身に同版の実装登録を要求する。"""

    def has_implementation(self, rule_id: str) -> bool:
        source = official_profile().ruleset
        return (
            self.ruleset_id == "card-fixture"
            and self.revision == source.revision
            and self.requirements == source.requirements
            and source.has_implementation(rule_id)
        )


def fixture(card: CardDefinition, seed: int = 7) -> tuple[GameEngine, GameState]:
    profile = official_profile()
    ref = profile.ruleset
    rules = _CardFixtureRules(
        "card-fixture",
        ref.revision,
        ref.factions,
        ref.deck_size,
        ref.copy_limit,
        ref.opening_hand_size,
        ref.hand_limit,
        ref.starting_health,
        ref.resource_cap,
        ref.requirements,
        ref.opening_rules,
        ref.match_rules,
    )
    unit = CardDefinition("fixture-unit", "1", "試験用の木人", "fixture-unit", None, 1, 1, 2)
    own = PlayerState(
        card.faction or "forestcraft",
        16,
        tuple(CardInstance(i, unit, 0, 0) for i in range(1, 5)),
        (CardInstance(5, card, 0, 0),),
        resource=rules.resource_cap,
        resource_max=rules.resource_cap,
        turns_taken=7,
    )
    rival = PlayerState(
        "forestcraft", 20, (), (), tuple(CardInstance(i, unit, 1, 1) for i in range(6, 11))
    )
    state = GameState(
        rules,
        (own, rival),
        0,
        Phase.TURN,
        1,
        cast(RandomState, Random(seed).getstate()),
        first_seat=0,
    )
    return GameEngine(rules, (card,), profile.battle_rules), state


def play(engine: GameEngine, state: GameState) -> Transition:
    for action in engine.legal_actions(state, 0):
        if action.kind == ActionKind.PLAY:
            return engine.apply(state, action)
    raise ValueError("この盤面では使用できません。PP・必要対象・裁定を確認してください")


def preview(pack: CompiledPack, card_id: str, seed: int) -> BattlePreview:
    card = pack.by_id(card_id)
    if pack.pack.visibility != "sample" or card.token:
        raise ValueError("手札使用の個別確認は自作サンプルの通常カードに限定しています")
    engine, state = fixture(card, seed)
    before = engine.observe(state, 0)
    current = before
    steps = []
    choices: list[Observation] = []
    events: list[ObservedEvent] = []
    while True:
        if current.phase == Phase.CHOICE:
            choices.append(current)
            candidates = [item for item in current.actions if item.kind == ActionKind.SELECT]
            candidates.sort(key=lambda action: -len(action.targets))
        else:
            candidates = [item for item in current.actions if item.kind == ActionKind.PLAY]
        if not candidates:
            raise ValueError("この盤面で実行できる候補がありません")
        action = candidates[0]
        steps.append(action)
        result = engine.apply(state, action)
        state = result.state
        events.extend(engine.observe_events(result.events, 0))
        current = engine.observe(state, 0)
        if current.phase != Phase.CHOICE:
            break
    return BattlePreview("card-play", before, current, tuple(steps), tuple(choices), tuple(events))


def _test_card(card: CardDefinition) -> tuple[str, ...]:
    """網羅できる型に限り、正負の期待値を実遷移と照合する。"""
    if card.token or card.direct_summon_turn or card.cost > official_profile().ruleset.resource_cap:
        return ()
    if card.kind == CardKind.SPELL:
        effects = card.abilities[0].effects
        if len(effects) != 1 or effects[0].kind != EffectKind.DRAW or effects[0].amount != 1:
            return ()
    elif (
        card.abilities
        or len(card.keywords) > 1
        or not card.keywords <= {Keyword.WARD, Keyword.RUSH, Keyword.STORM}
    ):
        return ()
    engine, state = fixture(card)
    own, rival = state.players
    checks = ["play-v1"]
    transition = play(engine, state)
    after = transition.state.players[0]
    if (
        after.resource != own.resource - card.cost
        or transition.events[0].kind != EventKind.CARD_PLAYED
    ):
        raise ValueError("使用イベントまたは支払いが不一致です")
    if card.cost:
        short = replace(state, players=(replace(own, resource=card.cost - 1), rival))
        if any(item.kind == ActionKind.PLAY for item in engine.legal_actions(short, 0)):
            raise ValueError("PP不足の検査に失敗しました")
        checks.append("short-pp-v1")
    if card.kind == CardKind.SPELL:
        if after.hand != own.deck[:1] or after.deck != own.deck[1:] or after.discard != own.hand:
            raise ValueError("単独ドローの移動先が不一致です")
        empty = replace(state, players=(replace(own, deck=()), rival))
        outcome = play(engine, empty).state.outcome
        if outcome is None or outcome.winner != 1:
            raise ValueError("空ドローの勝者が不一致です")
        return (*checks, "draw-one-v1", "empty-draw-v1")
    if after.hand or len(after.board) != 1 or after.board[0].definition != card:
        raise ValueError("使用したカードの場への移動が不一致です")
    full = replace(
        own, board=tuple(CardInstance(i, own.deck[0].definition, 0, 0) for i in range(11, 16))
    )
    if any(
        item.kind == ActionKind.PLAY
        for item in engine.legal_actions(replace(state, players=(full, rival)), 0)
    ):
        raise ValueError("満場での使用拒否に失敗しました")
    attacks = attack_actions(transition.state, 0)
    leader = any(item.target == Target(1) for item in attacks)
    follower = any(item.target == Target(1, 0) for item in attacks)
    if leader != (Keyword.STORM in card.keywords) or follower != (
        leader or Keyword.RUSH in card.keywords
    ):
        raise ValueError("登場ターンの攻撃対象が不一致です")
    reverse = replace(transition.state, active=1)
    targets = {item.target for item in attack_actions(reverse, 1)}
    if (Target(0) in targets) == (Keyword.WARD in card.keywords) or (Target(0, 0) in targets) != (
        card.kind == CardKind.FOLLOWER
    ):
        raise ValueError("守護またはアミュレットの攻撃対象が不一致です")
    return (*checks, "board-limit-v1", "attack-targets-v1")


@dataclass(frozen=True, slots=True)
class Check:
    card_id: str
    revision: str
    required_rules: tuple[str, ...]
    blocked: dict[str, str]
    tests: tuple[str, ...]
    status: str
    reason: str


def check_cards(pack: CompiledPack) -> tuple[Check, ...]:
    rules = official_profile().ruleset
    rows = []
    for card in pack.definitions:
        blocked = {key: status.value for key, status in rules.rule_failures(card.required_rules)}
        tests = () if blocked else _test_card(card)
        if blocked:
            status, reason = "held", "依存裁定が未検証です"
        elif Keyword.BANE in card.keywords:
            status, reason = "held", "必殺単独の承認根拠が台帳にありません"
        elif any(
            effect.kind == EffectKind.HEAL
            for ability in card.abilities
            for effect in ability.effects
        ):
            status, reason = "held", "回復単独の承認根拠が台帳にありません"
        elif not tests:
            status, reason = "rules_checked", "対象能力の個別テストが未登録です"
        else:
            status, reason = "tested", "個別テスト成功。人の承認が必要です"
        rows.append(
            Check(
                card.card_id,
                card.revision,
                tuple(sorted(card.required_rules)),
                blocked,
                tests,
                status,
                reason,
            )
        )
    return tuple(rows)

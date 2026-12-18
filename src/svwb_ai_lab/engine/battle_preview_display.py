"""自作盤面の結果を日本語の要約またはJSONで表示する。"""

from dataclasses import asdict
from json import dumps

from .battle_preview import SCENARIOS, BattlePreview, run_battle_preview
from .model import Action, ActionKind, CardView, EventKind, Keyword, Observation, Target

_FIXTURE = "自作の個別検証盤面です。正式対戦は開始していません。"
_EVENT_LABELS = {
    EventKind.CARD_PLAYED: "カードを使用",
    EventKind.ATTACKED: "攻撃を宣言",
    EventKind.DAMAGE: "ダメージ",
    EventKind.LEADERS_DAMAGED: "両リーダーに同時ダメージ",
    EventKind.HEALED: "回復",
    EventKind.DESTROYED: "破壊して墓場へ移動",
    EventKind.BANISHED: "消滅",
    EventKind.SUMMONED: "生成して場に出す",
    EventKind.DIRECT_SUMMONED: "デッキから直接召喚",
    EventKind.TRANSFORMED: "変身",
    EventKind.BARRIER_GRANTED: "バリアを付与",
    EventKind.EVOLVED: "進化",
    EventKind.SUPER_EVOLVED: "超進化",
    EventKind.EFFECT_RESOLVED: "効果の解決",
    EventKind.FINISHED: "終局",
    EventKind.CARD_DRAWN: "ドロー",
    EventKind.DRAW_OVERFLOW: "手札上限を超えたドロー",
    EventKind.TURN_STARTED: "ターン開始",
}
_ACTION_LABELS = {
    ActionKind.PLAY: "使用",
    ActionKind.ATTACK: "攻撃",
    ActionKind.EVOLVE: "進化",
    ActionKind.SUPER_EVOLVE: "超進化",
    ActionKind.SELECT: "追加選択",
    ActionKind.END_TURN: "ターン終了",
    ActionKind.CONCEDE: "投了",
}
_KEYWORD_LABELS = {
    Keyword.WARD: "守護",
    Keyword.RUSH: "突進",
    Keyword.STORM: "疾走",
    Keyword.STEALTH: "潜伏",
    Keyword.INTIMIDATE: "威圧",
    Keyword.BANE: "必殺",
    Keyword.DRAIN: "ドレイン",
    Keyword.AURA: "オーラ",
    Keyword.BARRIER: "バリア",
}


def _target(target: Target) -> str:
    area = "リーダー" if target.slot is None else f"場{target.slot + 1}"
    return f"席{target.seat}の{area}"


def action_text(action: Action) -> str:
    label = _ACTION_LABELS[action.kind]
    if action.source is not None:
        area = "手札" if action.kind == ActionKind.PLAY else "場"
        label += f" {area}{action.source + 1}"
    targets = (action.target,) if action.target is not None else action.targets
    if targets:
        label += " → " + "、".join(map(_target, targets))
    elif action.kind == ActionKind.SELECT:
        label += "（選択なし）"
    return label


def _board_card(card: CardView) -> str:
    keywords = "、".join(_KEYWORD_LABELS[keyword] for keyword in card.keywords)
    stats = "" if card.kind != "follower" else f" {card.attack}/{card.health}"
    return card.name + stats + (f"（{keywords}）" if keywords else "")


def _observation(label: str, view: Observation) -> list[str]:
    lines = [label]
    for seat, player in enumerate(view.players):
        board = "、".join(_board_card(card) for card in player.board) or "なし"
        barrier = "（バリア）" if player.barrier else ""
        lines.append(
            f"  席{seat}　体力 {player.health}{barrier}　PP {player.resource}/{player.resource_max}"
            f"　EP {player.ep}　SEP {player.sep}　手札 {player.hand_count}枚"
            f"　山札 {player.deck_count}枚　場 {board}"
        )
    hand = "、".join(f"{card.name}（{card.cost} PP）" for card in view.hand) or "なし"
    lines.append(f"  観測席の手札　{hand}")
    actions = "、".join(map(action_text, view.actions)) or "なし"
    lines.append(f"  合法行動　{actions}")
    for blocked in view.blocked_actions:
        lines.append(f"  裁定確認待ち　{action_text(blocked.action)}（{blocked.rule_id}）")
    if view.outcome is not None:
        reasons = {
            "concession": "投了",
            "empty_deck": "山札切れ",
            "turn_limit": "ターン上限",
            "rule_result": "個別ルール",
            "leader_health": "リーダー体力",
        }
        winner = view.outcome.winner
        result = (
            f"席{winner}の勝利"
            if winner is not None
            else {
                "both_lose": "両者敗北",
                "draw": "引き分け",
            }[view.outcome.kind]
        )
        lines.append(f"  終局　{result}（{reasons[view.outcome.reason]}）")
    return lines


def summary_text(result: BattlePreview) -> str:
    lines = [_FIXTURE, *_observation("行動前", result.before)]
    if result.scenario == "direct-summon":
        lines.append("指定した直接召喚の発動時点を解決")
    for index, action in enumerate(result.steps):
        label = "試した行動" if result.rule_id and not result.events else "実行した行動"
        lines.append(f"{label}　{action_text(action)}")
        if index < len(result.choices):
            lines.extend(_observation("追加選択中", result.choices[index]))
    lines.extend(_observation("行動後", result.after))
    lines.append(f"席{result.before.seat}本人の観測ログ（自分のドロー名を含む）")
    if not result.events:
        lines.append("  なし")
    for event in result.events:
        parts = [f"  席{event.seat}", _EVENT_LABELS[event.kind]]
        if event.card is not None:
            parts.append(event.card.name)
        if event.amount is not None:
            parts.append(str(event.amount))
        elif event.amounts is not None:
            first, second = event.amounts
            parts.append(f"席0に{first}点、席1に{second}点")
        if event.target is not None:
            parts.append(_target(event.target))
        lines.append("　".join(parts))
    if result.detail is not None:
        lines.append(f"裁定確認待ち　{result.detail}")
    return "\n".join(lines)


def json_result(result: BattlePreview) -> dict[str, object]:
    steps = [{"action_id": action.action_id, **asdict(action)} for action in result.steps]
    return {
        "profile": "component_fixture",
        "viewer": result.before.seat,
        "message": _FIXTURE,
        "scenario": result.scenario,
        "status": "waiting" if result.rule_id is not None else "passed",
        "rule_id": result.rule_id,
        "detail": result.detail,
        "action": steps[0] if steps else None,
        "steps": steps,
        "choices": [asdict(choice) for choice in result.choices],
        "before": asdict(result.before),
        "after": asdict(result.after),
        "events": [
            {"message": _EVENT_LABELS[event.kind], **asdict(event)} for event in result.events
        ],
    }


def render_battle_preview(scenario: str, seed: int, *, summary: bool) -> tuple[str, int]:
    if scenario != "all":
        try:
            result = run_battle_preview(scenario, seed)
        except Exception as error:
            detail = str(error) or "期待した行動候補がありません"
            failure = {"scenario": scenario, "status": "failed", "detail": detail}
            output = (
                f"{scenario}　失敗　{detail}" if summary else dumps(failure, ensure_ascii=False)
            )
            return output, 1
        output = (
            summary_text(result)
            if summary
            else dumps(json_result(result), ensure_ascii=False, indent=2)
        )
        return output, 0
    lines = [_FIXTURE]
    rows: list[dict[str, str | None]] = []
    failed = 0
    for name in SCENARIOS:
        try:
            result = run_battle_preview(name, seed)
        except Exception as error:
            failed += 1
            detail = str(error) or "期待した行動候補がありません"
            rows.append({"scenario": name, "status": "failed", "detail": detail})
            lines.append(f"{name}　失敗　{detail}")
        else:
            waiting = result.rule_id is not None
            status = "waiting" if waiting else "passed"
            rows.append({"scenario": name, "status": status, "rule_id": result.rule_id})
            label = f"裁定確認待ち（{result.rule_id}）" if waiting else "成功"
            lines.append(f"{name}　{label}")
    output = "\n".join(lines) if summary else dumps(rows, ensure_ascii=False, indent=2)
    return output, int(failed > 0)

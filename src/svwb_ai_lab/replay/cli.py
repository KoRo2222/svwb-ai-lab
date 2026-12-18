"""完全記録を表示用ログと分け、検証した遷移だけを投影する。"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from ..engine.battle_preview_display import _EVENT_LABELS, action_text
from ..engine.model import EventKind, Seat
from .codec import Document, load, plain, save
from .fixtures import FIXTURES
from .runner import Config, Mismatch, Result, record, verify

_STOPS = {
    "ruling": "裁定確認待ち",
    "finished": "終局",
    "limit": "手数上限",
    "no_candidates": "候補なし",
}
_VIEWS = {"public": "共通公開", "0": "席0本人", "1": "席1本人", "research": "研究用（非公開）"}


def configure(parser: argparse.ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="operation", required=True)
    for name, help_text in (
        ("record", "Random Agent の検証手順を非公開で保存"),
        ("inspect", "再検証した手順や視点別ログを表示"),
        ("verify", "保存された行動だけで再実行し照合"),
        ("batch", "複数seedで記録の有無を比較し一時ファイルを再生"),
    ):
        sub = commands.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        sub.add_argument(
            "--format", choices=("summary", "json"), default="summary", help="日本語要約またはJSON"
        )
        if name != "batch":
            sub.add_argument(
                "--file",
                required=True,
                type=Path,
                help="runs 配下のJSON（記録時は同名ファイルを置換）",
            )
        if name in ("batch", "record"):
            sub.add_argument("--fixture", choices=FIXTURES, default="workshop", help="自作盤面")
            sub.add_argument("--seed", type=int, default=7, help="基準seed")
            sub.add_argument("--match-id", default="demo", help="試合ID（英数字と - _）")
            sub.add_argument(
                "--limit", type=int, default=12, help="追加選択を含む最大手数（1〜256）"
            )
        if name == "batch":
            sub.add_argument("--count", type=int, default=5, help="連続するseedの件数（1〜50）")
        if name == "inspect":
            sub.add_argument(
                "--view",
                choices=tuple(_VIEWS),
                default="public",
                help="共通公開・席0・席1・非公開研究用",
            )
            sub.add_argument("--step", type=int, help="表示する手（1から。研究用以外では確定順）")


def inspect(result: Result, view: str, step: int | None = None) -> Document:
    if view not in _VIEWS:
        raise ValueError("表示する視点を指定してください")
    rows = []
    if view == "research":
        for action, row in zip(result.actions, result.document["steps"], strict=True):
            rows.append(
                {
                    "number": row["number"],
                    "actor": action.actor,
                    "action_id": action.action_id,
                    "label": action_text(action),
                    "events": [_EVENT_LABELS[EventKind(e["kind"])] for e in row["events"]],
                    "committed": row["committed"],
                    "rule": row["rule"],
                }
            )
    else:
        seat: Seat | None = None if view == "public" else 0 if view == "0" else 1
        for number, commit in enumerate(result.commits, 1):
            events = result.engine.observe_events(commit.events, seat)
            obs = result.engine.observe(commit.state, seat if seat is not None else 0)
            line = {
                "number": number,
                "events": plain(events),
                "players": plain(obs.players),
                "active": obs.active,
                "outcome": plain(obs.outcome),
            }
            if seat is not None:
                line["hand"] = plain(obs.hand)
            rows.append(line)
    if step is not None:
        if not 1 <= step <= len(rows):
            raise ValueError("この視点に指定した手はありません")
        rows = rows[step - 1 : step]
    if view == "research":
        return {
            "view": view,
            "rows": rows,
            "stop": result.stop,
            "rule": result.document["final"]["rule"],
            "blocked": result.document["final"]["blocked"],
        }
    return {"view": view, "rows": rows}


def _display(data: Document) -> str:
    lines = [f"自作盤面・{_VIEWS[data['view']]}のログ"]
    for row in data["rows"]:
        if data["view"] == "research":
            status = row["rule"] or ("確定" if row["committed"] else "選択中")
            lines.append(
                f"{row['number']}手目　席{row['actor']}　{row['label']}　"
                f"{status}　{row['action_id']}"
            )
            if row["events"]:
                lines.append("  一致　" + " → ".join(row["events"]))
        else:
            details = []
            for event in row["events"]:
                name = event["card"]["name"] if event["card"] else ""
                amount = event["amount"] if event["amount"] is not None else ""
                label = _EVENT_LABELS[EventKind(event["kind"])]
                details.append(f"席{event['seat']} {label} {name} {amount}".strip())
            lines.append(f"{row['number']}手目　" + " / ".join(details))
    if data["view"] == "research":
        lines.append(f"照合済み　停止理由　{_STOPS[data['stop']]} {data['rule'] or ''}")
    return "\n".join(lines)


def _batch(args: argparse.Namespace) -> Document:
    if not 1 <= args.count <= 50:
        raise ValueError("件数は1〜50を指定してください")
    configs = [
        Config(args.fixture, args.seed + i, args.match_id, args.limit) for i in range(args.count)
    ]
    Path("runs").mkdir(exist_ok=True)
    record(configs[0])
    start = perf_counter()
    baseline = [record(config, capture=False) for config in configs]
    without = perf_counter() - start
    rows = []
    with TemporaryDirectory(dir="runs") as directory:
        for config, control in zip(configs, baseline, strict=True):
            path = Path(directory) / "sample.json"
            start = perf_counter()
            run = record(config)
            size = save(path, run.document)
            seconds = perf_counter() - start
            checked = verify(load(path))
            if (
                control.state != checked.state
                or control.stop != checked.stop
                or control.attempts != checked.attempts
            ):
                raise ValueError("記録の有無で結果が変わりました")
            rows.append(
                {
                    "seed": config.seed,
                    "steps": run.attempts,
                    "stop": run.stop,
                    "rule": run.document["final"]["rule"],
                    "bytes": size,
                    "record_seconds": seconds,
                }
            )
    return {
        "status": "matched",
        "runs": rows,
        "without_seconds": without,
        "record_seconds": sum(row["record_seconds"] for row in rows),
        "bytes": sum(row["bytes"] for row in rows),
    }


def _execute(args: argparse.Namespace) -> tuple[Document, str]:
    if args.operation == "batch":
        data = _batch(args)
        summary = (
            f"自作盤面 {len(data['runs'])}件を照合　全件一致　"
            f"記録なし {data['without_seconds']:.3f}秒 / 保存込み {data['record_seconds']:.3f}秒"
            f"　合計 {data['bytes']} バイト"
        )
        for row in data["runs"]:
            summary += (
                f"\nseed {row['seed']}　{row['steps']}手　{_STOPS[row['stop']]} {row['rule'] or ''}"
            )
        return data, summary
    if args.operation == "record":
        result = record(Config(args.fixture, args.seed, args.match_id, args.limit))
        save(args.file, result.document)
        status, label = "recorded", "非公開記録を保存"
    else:
        result = verify(load(args.file))
        if args.operation == "inspect":
            data = inspect(result, args.view, args.step)
            return data, _display(data)
        status, label = "matched", "全手・イベント・最終状態が一致"
    final = result.document["final"]
    data = {
        "status": status,
        "fixture": result.document["header"]["config"]["fixture"],
        "attempts": result.attempts,
        "commits": len(result.commits),
        "stop": result.stop,
        "rule": final["rule"],
        "outcome": final["outcome"],
    }
    message = (
        f"自作盤面 {data['fixture']}（正式対戦外）　"
        f"{result.attempts}手 / 確定{len(result.commits)}件"
        f"　{label}　{_STOPS[result.stop]} {final['rule'] or ''}"
    )
    if result.state.outcome:
        winner = result.state.outcome.winner
        message += (
            f"席{winner}の勝利"
            if winner is not None
            else {"draw": "引分", "both_lose": "両者敗北"}[result.state.outcome.kind]
        )
    return data, message


def run(args: argparse.Namespace) -> int:
    code = 0
    try:
        data, message = _execute(args)
    except Mismatch as error:
        code = 2
        message = str(error)
        data = {
            "status": "mismatch",
            "step": error.step,
            "field": error.field,
            "expected": error.expected,
            "actual": error.actual,
        }
        if args.operation == "inspect" and args.view != "research":
            message = "検証不一致のため表示できません。非公開の verify で確認してください"
            data = {"status": "mismatch", "message": message}
    except (OSError, ValueError) as error:
        code = 1
        message = (
            "入力ファイルまたは保存先を確認してください"
            if isinstance(error, OSError)
            else str(error)
        )
        data = {"status": "error", "message": message}
    print(json.dumps(data, ensure_ascii=True) if args.format == "json" else message)
    return code

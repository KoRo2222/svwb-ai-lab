"""カード取り込み用CLI。表示はエンジンから分離する。"""

import argparse
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..engine.battle_preview_display import json_result, summary_text
from ..engine.errors import BattleUnsupportedError
from .catalog import Review, active, approve, catalogs, diff, dry_run
from .checks import preview
from .compiler import COMPILER_VERSION, compile_pack, describe
from .schema import Pack, parse_pack, read_input


def configure(parser: argparse.ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="operation", required=True)
    for name, label in (
        ("schema", "カードパックのJSON Schemaを表示"),
        ("validate", "入力の構造だけを確認"),
        ("import", "意味・参照・コンパイル・裁定・個別テストと差分を確認"),
        ("approve", "検証済みの全件を承認し、ローカルの有効版を切替"),
        ("list", "保存済みのカタログ版とハッシュを一覧表示"),
        ("preview", "自作カードの手札使用を個別盤面で確認"),
    ):
        command = commands.add_parser(name, help=label, description=label, allow_abbrev=False)
        if name not in ("list", "schema"):
            command.add_argument("--file", type=Path, required=True, help="ローカルのUTF-8 JSON")
        command.add_argument(
            "--format",
            choices=("json", "summary"),
            default="json" if name == "schema" else "summary",
            help="JSONまたは日本語要約",
        )
        if name == "import":
            command.add_argument(
                "--dry-run", action="store_true", required=True, help="保存せずに検査"
            )
        if name == "approve":
            command.add_argument("--review-hash", required=True, help="検査結果の承認対象ハッシュ")
            command.add_argument("--reviewer", required=True, help="承認者の識別名")
        if name == "preview":
            command.add_argument("--card", required=True, help="手札で使用するカードID")
            command.add_argument("--seed", type=int, default=7, help="乱数シード")


def _report(result: Review, approved: bool) -> tuple[dict[str, Any], str]:
    compiled = result.compiled
    pack = compiled.pack
    status = "approved" if approved else "tested" if result.eligible else "held"
    label = {
        "approved": "承認済み・有効版",
        "tested": "承認可能・未保存",
        "held": "承認保留・未保存",
    }[status]
    lines = [
        f"{pack.pack_id} 第{pack.pack_version}版　{len(pack.cards)}件　{label}",
        f"対象 {pack.ruleset_id} / {pack.ruleset_revision}　正式対戦の開始許可は別途必要です",
        f"内容 SHA-256 {compiled.content_hash}",
        f"承認対象 {result.review_hash}",
    ]
    rows = []
    for card, check in zip(compiled.definitions, result.checks, strict=True):
        reason = "承認済み" if approved else check.reason
        lines.append(f"{card.card_id} 第{card.revision}版　{reason}")
        lines.append("  必要裁定 " + " ".join(check.required_rules))
        if check.blocked:
            lines.append("  保留 " + " ".join(f"{k}={v}" for k, v in check.blocked.items()))
        elif check.tests:
            lines.append("  合格 " + " ".join(check.tests))
        rows.append(
            {
                **asdict(check),
                "reason": reason,
                "status": "approved" if approved else check.status,
                **describe(card),
            }
        )
    output: dict[str, Any] = {
        "status": status,
        "eligible": result.eligible,
        "pack_id": pack.pack_id,
        "pack_version": pack.pack_version,
        "compiler_version": COMPILER_VERSION,
        "schema_version": pack.schema_version,
        "ruleset_id": pack.ruleset_id,
        "ruleset_revision": pack.ruleset_revision,
        "content_hash": compiled.content_hash,
        "review_hash": result.review_hash,
        "completed": ["structured", "semantic", "compiled"],
        "cards": rows,
    }
    if all(row.status != "held" for row in result.checks):
        output["completed"].append("rules_checked")
    if result.eligible:
        output["completed"].append("tested")
    if approved:
        output["completed"].append("approved")
    if not approved:
        prior = active()
        changes = diff(pack, prior.compiled.pack if prior else None)
        output["diff"] = changes
        lines.append(
            f"有効版との差分　追加 {len(changes['added'])}"
            f"　変更 {len(changes['changed'])}　削除 {len(changes['removed'])}"
        )
    return output, "\n".join(lines)


def _execute(options: argparse.Namespace) -> tuple[dict[str, Any], str]:
    operation = options.operation
    if operation == "schema":
        return (
            Pack.model_json_schema(),
            "スキーマ第1版　フォロワー・スペル・アミュレット。詳細は --format json",
        )
    if operation == "list":
        entries = catalogs()
        lines = [
            f"{'有効' if entry.active else '保存'}　{entry.pack_id} 第{entry.pack_version}版"
            f"　{entry.content_hash}"
            for entry in entries
        ]
        return {"catalogs": [asdict(entry) for entry in entries]}, "\n".join(
            lines
        ) or "承認済みカタログはありません"
    raw = read_input(options.file)
    if operation == "approve":
        return _report(approve(raw, options.review_hash, options.reviewer), True)
    pack = parse_pack(raw)
    if operation == "validate":
        return {
            "status": "structured",
            "count": len(pack.cards),
        }, f"構造検証成功　{len(pack.cards)}件。意味検証・承認は未実施です"
    if operation == "preview":
        result = preview(compile_pack(pack), options.card, options.seed)
        return json_result(
            result
        ), "手札使用のみの検証です。カード承認は行いません。\n" + summary_text(result)
    return _report(dry_run(pack), False)


def run(options: argparse.Namespace) -> int:
    code = 0
    try:
        data, message = _execute(options)
    except (ValueError, OSError, sqlite3.Error) as error:
        code = 1
        message = (
            str(error)
            if isinstance(error, ValueError)
            else "ローカルファイルまたはカタログを読み書きできません"
        )
        data = {"status": "rejected", "reason": message}
        if isinstance(error, BattleUnsupportedError):
            data.update(status="held", rule_id=error.rule_id)
    if options.format == "json":
        print(json.dumps(data, ensure_ascii=True, indent=2))
    else:
        print(message)
    return code

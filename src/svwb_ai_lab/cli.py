"""CLIの入口。"""

import argparse
from collections.abc import Sequence
from importlib.metadata import version

from .engine.battle_preview import SCENARIOS


def main(argv: Sequence[str] | None = None) -> int:
    """操作を解析し、引数なしの場合はヘルプを表示する。"""
    parser = argparse.ArgumentParser(
        prog="svlab",
        description="カードゲーム開発向けのオフライン研究ツール。",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {version('svwb-ai-lab')}",
    )
    commands = parser.add_subparsers(dest="command")
    from .cards.cli import configure
    from .replay import cli as replay

    replay.configure(
        commands.add_parser("replay", help="自作盤面の記録・表示・再生検証", allow_abbrev=False)
    )

    configure(
        commands.add_parser(
            "cards", help="ローカルカードの検証・承認・個別確認", allow_abbrev=False
        )
    )
    engine_preview = commands.add_parser(
        "engine-preview",
        help="自作検証盤面の指定席の観測を表示",
        allow_abbrev=False,
    )
    engine_preview.add_argument("--seed", type=int, default=7)
    engine_preview.add_argument("--seat", type=int, choices=(0, 1), default=0)
    engine_preview.add_argument("--start-turn", action="store_true")
    commands.add_parser(
        "rules-status",
        help="対象版のルール値、裁定の対応状況、開始を保留する理由を表示",
        allow_abbrev=False,
    )
    component = commands.add_parser(
        "rule-preview", help="対象版の値で個別の状態遷移を確認", allow_abbrev=False
    )
    component.add_argument(
        "scenario",
        choices=("opening", "mulligan", "pp", "turn", "turn-limit"),
        help="配布・引き直し・PP・手番交代・ターン上限の検証項目",
    )
    component.add_argument("--seed", type=int, default=7, help="乱数シード")
    component.add_argument("--seat", type=int, choices=(0, 1), default=0, help="観測する座席")
    battle = commands.add_parser(
        "battle-preview", help="カード使用・戦闘・進化・効果を自作盤面で確認", allow_abbrev=False
    )
    battle.add_argument(
        "scenario",
        choices=(*SCENARIOS, "all"),
        help="個別検証する処理（all は全件の結果一覧）",
    )
    battle.add_argument("--seed", type=int, default=7, help="乱数シード")
    battle.add_argument(
        "--format",
        choices=("json", "summary"),
        default="json",
        help="出力形式（json は既定、summary は日本語の要約）",
    )
    options = parser.parse_args(argv)
    if options.command == "replay":
        return replay.run(options)
    if options.command == "cards":
        from .cards.cli import run

        return run(options)
    if options.command == "engine-preview":
        from .engine.preview import preview

        print(preview(options.seed, 0 if options.seat == 0 else 1, options.start_turn))
    elif options.command == "rules-status":
        from .engine.profiles import official_report

        print(official_report())
    elif options.command == "rule-preview":
        from .engine.components import preview_component

        print(preview_component(options.scenario, options.seed, 0 if options.seat == 0 else 1))
    elif options.command == "battle-preview":
        from .engine.battle_preview_display import render_battle_preview

        output, exit_code = render_battle_preview(
            options.scenario, options.seed, summary=options.format == "summary"
        )
        print(output)
        return exit_code
    else:
        parser.print_help()
    return 0

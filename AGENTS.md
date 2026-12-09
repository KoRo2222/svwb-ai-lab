# SVWB AI Lab — Codex repository instructions (v2.0)

## Mission
Build an independent, offline AI research and game-development support platform targeting Shadowverse: Worlds Beyond (SVWB) battle-rule fidelity, with importable card packs, self-play, deck search, balance optimization, QA and optional LLM-assisted effect authoring. It is an unofficial personal portfolio, not a real-game bot or public game service.

## Read in this order
`docs/PROJECT.md`, `docs/RULES.md`, `docs/CARDS.md`, `docs/AI_EXPERIMENTS.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/PROGRESS.md`. `START_HERE.md` contains launch/continuation prompts. These v2 documents supersede SV-Lite/v1 plans.

## Non-negotiables
- Do not invent simplified substitute rules. Implement verified official battle rules incrementally; unresolved rule semantics and unsupported effects must fail closed, be tracked, and never silently become no-ops. Do not claim full compatibility until validated. A smaller card pool is permitted; ordinary constructed battles retain the real deck and battle rules.
- Only independent code and user-provided, authorized local inputs. No real game client connection, hooks, packet inspection, reverse engineering, scraping, account credentials, automation, overlays or live assistance. No automatic fetch of card data. Do not send private card files to external LLM APIs without explicit approval. Local data/assets/results must not enter Git, CI, telemetry, or public builds. Public demo works without real cards; use original fixtures. Do not claim official endorsement.
- All game transitions flow through deterministic headless engine; no UI/ML/network dependencies in core. Player agents receive only player-perspective observation and legal action candidates; no opponent hidden information/RNG state. Privileged QA and post-game replay clearly separated.
- Data import is not equivalent to simulation support. Validate, compile, test and explicitly approve before activation; reject unknown opcodes, invalid references, unsupported mechanics and unverified cards. Never execute imported arbitrary code or LLM-generated executable code.
- Work one milestone or vertical slice per session. Inspect repo status and environment before edits, preserve user work. Ask before creating a remote, installing system dependencies, spending money, using private data externally or running expensive training. Choose reversible defaults for small gaps; log decisions. Do not rewrite existing implementation blindly.
- Python 3.11 proposed; verify compatible versions, use uv/lock or documented fallback. CPU required; GPU optional. Use type hints, small modules, explicit versions, seeds, and tests. Japanese docs and progress, English code identifiers.
- No fabricated test passes, charts, experiment results, or screenshots. Run relevant tests, lint, formatting check and type checks; record exact commands/results and blockers. Update progress, rule coverage, ADRs and artifact provenance. Do not mark a milestone complete until acceptance gates are met. No secrets or raw local data in logs or git.

## 表示言語と開発言語

- GUI、CLIのヘルプと実行結果、自作のエラーと警告、対戦ログ、リプレイ、分析・グラフ、文書、コメントとdocstring、コミットメッセージ、利用者とのやりとりには原則として日本語を使う。
- コードの識別子、パス・ファイル名、APIキー、JSONスキーマのフィールド名などは英語で記述する。PPO、Self-Play、Action Maskingなどの専門用語は慣用表記を使える。
- 表示文言は内部の状態・識別子から分離する。既存の英語表示は各工程の変更範囲に合わせて段階的に日本語化する。

## 工程完了時のプッシュ

各工程の完了条件と関連するテスト・静的検査を確認し、公開対象の差分をレビューしてから、日本語のメッセージでコミットし、既存の `origin/main` へプッシュする。この操作は工程ごとの再承認を要しない。個別の依頼でプッシュの保留や別ブランチが指定された場合は、その指示を優先する。

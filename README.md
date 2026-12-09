# SVWB AI Lab

カードゲーム開発者がカード性能・戦術・バランス・不具合を検証するための、ローカル専用の独立した研究開発基盤です。Shadowverse: Worlds Beyond の通常構築対戦ルールへの適合を長期目標とします。Cygames および公式ゲームとは非提携で、公式クライアントへの接続・操作機能は設けません。

M0 では開発環境と CLI の起動を確認できます。対戦エンジン、カード取込、学習、ダッシュボードは今後のマイルストーンで扱います。

M1.1 の成果は [個別裁定と初期デッキの調査記録](docs/M1_1_RULE_RESEARCH.md) と [エンジン設計](docs/adr/0002-headless-transitions.md) にあります。CLI で対戦を開始できるのは、初期デッキに必要な裁定の確定・実装・検証後です。

## 開発環境

Windows x64 または Ubuntu x64、CPython 3.12、uv 0.10.6 を使用します。uv は既存の互換 Python を利用できます。GitHub Actions は CPU 上で同じチェックを実行します。

```console
uv sync --locked --group dev
uv run --locked svlab --help
uv run --locked svlab --version
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
```

`uv sync` がプロジェクト直下に `.venv/` を作成します。初回同期には依存配布元への接続が必要です。同期済み環境では `uv run --offline --locked svlab --help` を実行できます。既定のインストール対象は CLI と開発依存です。後続機能向けの依存グループも `uv.lock` に記録し、導入時に対応する機能と合わせて検証します。

## データと公開範囲

| 場所 | 内容 |
|---|---|
| `data/sample/`、`data/schemas/`、`data/rulesets/` | 自作サンプル、スキーマ、出典付きで独自記述したルール設定 |
| `data/local/`、`assets/local/` | 適法に用意したローカル入力と任意の画像 |
| `runs/`、`checkpoints/` | 実験結果、リプレイ、モデルなどのローカル成果物 |

公開準備時は自作ソース、テスト、技術資料、公開用に確認したサンプルデータをパス指定でステージし、`git ls-files` と `git diff --cached` で内容を確認します。公開名称とライセンスは決定待ちです。

## 開発文書

- 目的・公開方針と開発順序は [プロジェクト定義](docs/PROJECT.md) と [ロードマップ](docs/ROADMAP.md) を参照してください。
- 裁定の根拠と検証状況は [ルール仕様](docs/RULES.md) と [ルール台帳](docs/rule_coverage.csv) に記録します。
- 設計と検証記録は [アーキテクチャ](docs/ARCHITECTURE.md)、[ADR](docs/adr/0001-m0-foundation.md)、[進捗](docs/PROGRESS.md) を参照してください。

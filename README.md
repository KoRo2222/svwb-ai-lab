# SVWB AI Lab

カードゲーム開発者がカード性能・戦術・バランス・不具合を検証するための、ローカル専用の独立した研究開発基盤です。Shadowverse: Worlds Beyond の通常構築対戦ルールへの適合を長期目標とします。Cygames および公式ゲームとは非提携で、公式クライアントへの接続・操作機能は設けません。

現在は外部JSONから自作カードを検証し、個別盤面でエンジンの遷移を確認できます。正式対戦は必須36裁定のうち7件が未解決です。学習・ダッシュボードは後続工程です。

## Random Agent の判断を一手ずつ再現する

Windows PowerShell で次の順に実行します。自作盤面に限った実験です。各コマンドは別プロセスで動きます。`record` は同名ファイルを置換します。完全記録と研究用表示には非公開情報が含まれるため、Gitへの追加や共有は避けてください。

```powershell
Set-Location C:\SVWB-AI-Lab
$p = 'runs/m15-demo.json'
uvx uv@0.10.6 run --locked svlab replay record --fixture choice --seed 7 --limit 12 --file $p
uvx uv@0.10.6 run --locked svlab replay inspect --file $p --view research
uvx uv@0.10.6 run --locked svlab replay verify --file $p
```

期待結果は「12手 / 確定10件」「全手・イベント・最終状態が一致」「手数上限」です。冒頭の使用、必須選択、任意選択の見送りが3手目でまとめて確定します。`verify` は保存した行動列を使って初期状態から再実行し、Agentを呼びません。

```powershell
uvx uv@0.10.6 run --locked svlab replay inspect --file $p --view research --step 3
uvx uv@0.10.6 run --locked svlab replay inspect --file $p --view public --step 1
uvx uv@0.10.6 run --locked svlab replay inspect --file $p --view 0 --step 1 --format json
uvx uv@0.10.6 run --locked svlab replay batch --fixture workshop --seed 7 --limit 12 --count 20
```

既定の共通公開と席別（`0` / `1`）には確定した手だけを順に表示します。本人だけが自分のドロー名を確認できます。全コマンドで `--format json` を選べます。照合成功は終了コード0で、裁定待ちも再現できれば成功です。入力・保存エラーは1、照合不一致は2です。引数の誤りでも2になるので、機械判定にはJSONの `status` も使ってください。

自作パックの `workshop` と `survey`、追加選択の `choice`、誘発連鎖の `chain`、終局確認の `lethal`、裁定待ちを試せる `choice-wait`・`blocked`・`empty-draw` を収録。選択と到達点はseedによります。[再生仕様](docs/adr/0004-random-replay.md) · [対戦画面の静止モックと設計案](docs/GUI.md)

## カード取り込みを試す

リポジトリ直下で実行します。uv 0.10.6 が必要です。PATH 上の uv が指定範囲外の場合、以下の `uv` を `uvx uv@0.10.6` に置き換えられます。

```console
uv run --locked svlab cards schema
uv run --locked svlab cards validate --file data/sample/workshop.json
uv run --locked svlab cards import --file data/sample/workshop.json --dry-run
uv run --locked svlab cards import --file data/sample/survey.json --dry-run
uv run --locked svlab cards import --file data/sample/laboratory.json --dry-run --format json
uv run --locked svlab cards preview --file data/sample/laboratory.json --card idea
uv run --locked svlab cards preview --file data/sample/laboratory.json --card assemble
uv run --locked svlab cards list
```

上記は保存しません。工房5種と測量隊14種は個別テストが通り、人による承認待ちです。実験用10種のパックは一括承認を保留します。`idea` はドロー後の追加選択、`assemble` はトークン2体の生成を個別に検証します。日本語要約と `--format json` を選べます。スキーマの既定出力はJSONです。

承認するときだけ、内容と個別検査を確認したパックの `review_hash` と承認者名を指定します。保存先はGit対象外の `data/local/catalog.sqlite3`。有効版は1つで、旧版も保持します。詳細は [カード仕様](docs/CARDS.md) と [ADR 0003](docs/adr/0003-card-import.md) を参照してください。

```console
uv run --locked svlab cards approve --file data/sample/workshop.json --review-hash <確認した承認対象ハッシュ> --reviewer <承認者名>
```

M1.1 の成果は [個別裁定と初期デッキの調査記録](docs/M1_1_RULE_RESEARCH.md) と [エンジン設計](docs/adr/0002-headless-transitions.md) にあります。CLI で対戦を開始できるのは、初期デッキに必要な裁定の確定・実装・検証後です。

M1.2 の `engine-preview` は自作の果樹園fixtureから、指定席の観測をJSONで表示します。1つ目のコマンドは初期手札、2つ目は最初のターン開始時の資源・ドロー・合法候補を確認できます。 [検証範囲](docs/M1_2_ENGINE.md)

```console
uv run --locked svlab engine-preview --seed 7 --seat 1
uv run --locked svlab engine-preview --seed 7 --seat 1 --start-turn
```

`uv run --locked svlab rules-status` は正式ルール参照プロファイルの設定値、裁定の確認・実装状況、開始可否と理由をJSONで表示します。現在は必須裁定の実装と検証が残っているため、正式対戦は開始不可です。

`rule-preview` は対象版の値を使い、自作の検証状態から個別の処理を実行します。

```console
uv run --locked svlab rule-preview opening --seed 7 --seat 1
uv run --locked svlab rule-preview mulligan --seed 7 --seat 1
uv run --locked svlab rule-preview pp
uv run --locked svlab rule-preview turn
uv run --locked svlab rule-preview turn-limit
```

`uv run --locked svlab battle-preview --help` で、カード使用・交戦・進化・効果などの検証シナリオを確認できます。`uv run --locked svlab battle-preview combat` は交戦前後の指定席の観測と日本語のイベントログを表示します。 [M1.3の対応範囲](docs/M1_3_BATTLE.md)

`uv run --locked svlab battle-preview all --format summary` は自作盤面の結果を一覧表示します。`all` を `extra-choice`、`super-combat`、`super-lethal`、`post-attack` などに置き換えると、個別の盤面・合法行動・裁定確認待ちの理由を確認できます。`--format json` は既定の詳細出力です。

`direct-summon`、`transform`、`clash-barrier`、`super-barrier` では、直接召喚の発動時点、変身、交戦時のバリア消費、超進化の追加1点が防がれる状態を確認できます。 [対応範囲と手動確認計画](docs/M1_3_BATTLE.md)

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

`uv sync` がプロジェクト直下に `.venv/` を作成します。初回同期には依存配布元への接続が必要です。同期済み環境では `uv run --offline --locked svlab --help` を実行できます。既定のインストール対象は CLI、カード検証用Pydantic、開発依存です。後続機能向けの依存グループも `uv.lock` に記録しています。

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

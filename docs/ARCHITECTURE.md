# アーキテクチャ / UI / 開発環境

## 技術選択（暫定）
M0 の開発基盤は CPython 3.12、uv、pytest、Hypothesis、Ruff、mypy、Git/GitHub Actions。対象は Windows x64 と Ubuntu x64。後続候補の PyTorch CPU、Gymnasium、Stable-Baselines3 / SB3-Contrib MaskablePPO、NumPy、pandas、Pydantic、Optuna、Streamlit、Plotly は依存グループでロックし、機能の導入時に再評価する。SQLite は標準ライブラリ版を使用する。選定理由は [ADR 0001](adr/0001-m0-foundation.md) を参照。

CPU必須、CUDAは任意。GPU RTX 3060 Ti / RAM16GBを参考に小さなモデル・バッチから始める。学習速度の主張は実測のみ。学内計算資源の利用は別途ユーザー承認・利用規則確認。C++/Rust、React/FastAPI、分散学習はボトルネック計測後に必要なら追加。不要な外部サービスやAPIキーを必須にしない。

## 表示言語

UI、CLIのヘルプと実行結果、自作のエラー、対戦ログ、リプレイ、分析・グラフの表示文言は原則日本語。コード識別子・ファイル名・JSONのフィールド名と内部値は英語とする。CLI・GUI・分析アダプターで表示を扱い、エンジンからは安定したコードと構造化された値を返す。専門用語は慣用表記を使い、既存表示は段階的に更新する。

## データフロー

M1.5では `replay/fixtures.py` が固定した自作盤面を構築し、`replay/runner.py` が各席の観測生成と遷移を仲介する。`agents/random_agent.py` は本人の観測からだけ行動を選ぶ。再生時は保存IDを現在の候補と照合して同じ遷移APIに渡す。`replay/codec.py` は非公開の記録を扱い、`replay/cli.py` は再検証済みイベントを視点別に表示する。正式開始APIや運用DBへの接続はない。 [乱数・ハッシュ・確定境界](adr/0004-random-replay.md) · [将来のGUIと視点別の参照](GUI.md)

M1.4から `cards/schema.py` が外部JSONとPydanticを扱います。`compiler.py` が参照順に既存エンジンの不変型を組み立て、`dependencies.py` が必要裁定を導出します。`checks.py` は同版の実装登録を照合し、個別の遷移を検査します。`catalog.py` はSQLiteの有効版と履歴を管理し、保存時と再読込時に再計算します。エンジンはDBや外部入力形式に依存しません。 [承認境界と比較案](adr/0003-card-import.md)

エンジンの型、意思決定境界、効果の処理順、自己対戦の計算量と代替設計は [ADR 0002](adr/0002-headless-transitions.md) を参照。最初に扱う裁定と開始を保留する条件は [M1.1 調査記録](M1_1_RULE_RESEARCH.md) に記載した。

```
Original sample pack / authorized local card pack
       ↓
Importer → DSL validation → fixture tests → human approval
       ↓
Versioned catalog + ruleset → deterministic Rule Engine
       ↓                           ↓
Observation + legal actions       privileged QA fixtures
       ↓                           ↓
Battle AI / Self-play / Deck Lab / Balance Lab / QA Lab
       ↓
Versioned experiments + replay + metrics → local dashboard
```
Engineは純粋なdomain/engine層に置き、ML・DB・UI・外部通信に依存しない。AIと評価は共通の合法行動APIを利用する。LLMはカード定義の補助で、対戦エンジンに依存させない。データと計算コードを分離する。

## 推奨構成
```
svwb-ai-lab/
├── AGENTS.md / START_HERE.md / README.md
├── pyproject.toml / uv.lock / .gitignore
├── docs/                         # 計画・ルール台帳・ADR・実験手順
├── configs/                      # 公開サンプル設定
├── data/
│   ├── schemas/                  # card, pack, ruleset, patch, replay
│   ├── rulesets/                 # 独自記述の版管理されたルール設定
│   ├── sample/                   # オリジナルカード、デッキ、QA fixtures
│   └── local/                    # 非公開実カード、原文、版、デッキ
├── assets/local/                 # 非公開画像
├── src/svwb_ai_lab/
│   ├── domain/                   # immutable definitions, state/action/observation
│   ├── engine/                   # rule registry, actions, events, combat, zones, RNG
│   ├── cards/                    # importer, catalog, DSL/validator/interpreter, patch
│   ├── agents/                   # random, heuristic, PPO, optional search
│   ├── envs/                     # adapter, encoder, masks
│   ├── training/                 # self-play, pool, checkpoints
│   ├── evaluation/               # runner, statistics, benchmark
│   ├── deck_lab/ / balance_lab/ / qa_lab/
│   ├── llm_card/                 # optional LLM adapter + validation workflow
│   ├── storage/                  # run manifests, logs, sqlite index
│   ├── dashboard/                # local research UI
│   └── cli.py
├── tests/{unit,integration,property,fixtures}/
├── runs/                         # 全出力をignore; curated公開結果は別管理
└── .github/workflows/ci.yml
```

## CLI

実装済みのコマンドと確認方法は [README](../README.md) を参照。以下は後続機能を含む利用例。
```
uv sync --group dev
uv run svlab rules coverage
uv run svlab cards import --file data/local/example.json --dry-run
uv run svlab cards validate --file data/sample/workshop.json
uv run svlab cards list
uv run svlab battle --config configs/battle_smoke.yaml
uv run svlab evaluate --config configs/eval_smoke.yaml
uv run svlab train --config configs/train_smoke.yaml
uv run svlab balance --config configs/balance_pilot.yaml
uv run svlab evolve --config configs/deck_pilot.yaml
uv run svlab qa --config configs/qa_smoke.yaml
uv run svlab replay --file <local-replay> --verify
uv run streamlit run src/svwb_ai_lab/dashboard/app.py --server.address 127.0.0.1
uv run pytest
```
引数は実装時に統一してREADMEに記載。CLIのデフォルトは軽量smoke。長時間処理は予算・キャンセル・checkpoint・run statusを管理。設定と出力の公開/非公開区分を伝播する。ローカル入力を含むrunはprivateとする。

## ローカルUI
公式のロゴやUIを複製せず、研究用ダッシュボードを独自デザイン。初期はCLIで実行した結果を読み込むread-only UI（カード登録は後に拡張）。インターネット公開・認証・本番サーバは作らない。カード画像なしで操作可能。任意のローカル画像参照はpublic demoで無効。空状態、実行中、失敗、未対応、終了理由を明示。架空データはsampleと明記し実績に混ぜない。

| 画面 | 機能 |
|---|---|
| Overview | 実験数、対応ルール/カード数、run status、実際の指標 |
| Card Studio | JSON/CSV取込、draft、DSL編集、検証、承認、版差分、未対応理由 |
| Battle Arena | 独立AI対AI、人間vsAIは任意、盤面・HP/PP/EP/SEP・行動ログ |
| Training | 実測学習曲線、seed別比較、opponent pool、モデル |
| Balance Lab | 調整パラメータ、対面行列、先後差、CI、前後差、目的関数・副作用 |
| Deck Lab | デッキ候補、世代曲線、比較、採用カード |
| QA Lab | 検出種別、深さ・予算、再現行動、known/unknown、誤検出 |
| Replay | action/turn移動、hash、事後のprivileged表示の切替（ローカルのみ） |
| Reports | 実験条件・結果・限界のエクスポート、公開版レビュー |

## テストと公開ガード
- pytest unit/integration、Hypothesis、replay determinism、schema/invalid input、漏洩テスト。GitHub Actionsは小規模CPUテストのみ。学習や実カードは含めない。
- 100/1000試合の速度、メモリ、actions/secを記録し、実測後に並列化。乱数をworkerに独立割当て、集計順を固定。学習のハードウェア/ライブラリ差による非決定性を明記。
- `.gitignore` に data/local/, assets/local/, runs/, checkpoints/, .env, .venv, caches を初回から追加。既存Git履歴を確認（ignoreだけで既追跡データは消えない）。公開データは明示的allowlistを使う。git diff/ls-files、秘密・巨大ファイル・権利レビューをリリース前に行う。privateの結果が混ざった場合はpushせず人間に報告。
- 依存ライセンス、公開ライセンス、商標誤認、実験データの由来をチェック。READMEで非公式・非提携、公式ゲームに接続しないことを表示。公開は本人承認後。

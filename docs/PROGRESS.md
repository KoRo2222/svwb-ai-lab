# 進捗・設計判断 v2.0

初期記録（2026-12-09）。v2 文書を作成した時点では実装、テスト、実験は未実施。

M0 は本人承認済み。M1.1 の調査・設計が完了（2026-12-09）。次は M1.2。

## 合意済みの方向性
- SVWB通常対戦ルールへの完全準拠を最終目標。SV-Liteを廃止。カード数を段階的に増やす。
- 独立エンジン、外部カードインポート、ローカル専用アプリ、公開コードとprivateデータ分離。
- AIによるゲーム開発支援が主目的。自己対戦、バランス最適化、QA、デッキ探索、LLM支援。

## 暫定判断・未確定
- 表示名 SVWB AI Lab、後続機能の依存候補、PPO 候補上限、実験予算、2027-03-31 就活版目標は暫定。正式名称・公開ライセンス・利用する実カードの権利は本人確認。
- 公式公開情報だけでは裁定全件を確定できていない。台帳を埋めてから個別実装。
- 作業フォルダには v2 文書と台帳があり、旧v1コードと Git 履歴は見つからなかった。

## 2026-12-09 / M0 実装計画

1. ルートと v2 文書を照合し、実行環境・公開境界・依存候補の互換性を確認する。
2. ローカル Git と `src` レイアウトを用意する。実行時依存が空の CLI と開発依存をロックし、後続機能の依存候補は既定でインストールしないグループとして同じロックで解決する。
3. CPU CI、公開対象パス、ルール台帳の構造テスト、README と ADR を整える。状態遷移や公式裁定には着手しない。
4. ロック・パッケージ・CLI・テスト・静的チェック・公開境界をローカルで確認し、実測結果と残課題を記録する。次のタスクを M1.1 に設定して終了する。

## 2026-12-09 / M0 実績

### M0.1 実行環境と初期状態

| 確認項目 | 実行コマンドと結果 |
|---|---|
| 作業ツリー | `Get-ChildItem -Force`、`rg --files --hidden -g '!.git/**'`。指定の v2 文書・台帳計 11 ファイル。既存コードは見つからなかった。 |
| Git | `git status --short --branch`、`git rev-parse --show-toplevel` は初回にリポジトリ未検出。Git 2.45.1.windows.1 で `git init -b main` を実行。ローカル `main` にコミット・ステージ済みファイル・リモートは 0 件。 |
| OS と CPU | `Get-CimInstance Win32_OperatingSystem` と `Get-CimInstance Win32_Processor`。Windows 11 Home 64-bit（10.0.26300）、Intel Core i7-13700F、16 コア・16 論理プロセッサ（OS 報告値）。PowerShell 5.1.26100.10068。 |
| メモリと GPU | `Get-CimInstance Win32_ComputerSystem`、`nvidia-smi`。RAM 15.85 GiB、GeForce RTX 3060 Ti 8192 MiB、ドライバ 621.24。CUDA UMD 表示は 13.5。PATH 上に `nvcc` は見つからず、CUDA 実行は未検証。 |
| Python と uv | `python --version` は 3.12.10、`py -0p` と `uv python list --only-installed` で 3.12.10 と 3.14.3 を確認。uv 0.10.6。 |
| Linux | `wsl --list` はディストリビューション未登録。Ubuntu は CI の対象および依存解決で確認した対象。 |

### M0.2–M0.3 実装と判断

- `.python-version`、`pyproject.toml`、`uv.lock`、`.venv/`、`src/svwb_ai_lab/` を用意。CLI 0.1.0 は引数なしと `--help` でヘルプ、`--version` で版を表示し、未対応の入力を使用法エラーで返す。
- `tests/unit/`、`tests/integration/`、`tests/property/` に台帳・インストール済み CLI・引数拒否のテストを追加。GitHub Actions は Ubuntu 24.04 と Windows Server 2025 の CPU ジョブで固定版 uv を使い、開発グループを検証する。
- `.gitignore`、README、`data/sample/README.md` で公開対象とローカル用パスを明示。将来用のモジュール・設定・データ定義のディレクトリは最初のファイルを追加する時点で作成する。
- [ADR 0001](adr/0001-m0-foundation.md) に 3.12、`src` レイアウト、標準ライブラリ CLI、独立エンジン、データ分離、候補依存の固定と代替案を記録した。実カード、公式素材、実験成果物の生成・取得は 0 件。ビルド確認には仮の入力だけを使い、成果物は一時環境で検証した。
- [ルール台帳](rule_coverage.csv) は既存内容を保存。全 17 分類が `unknown`。M0 では CSV の構造を検証した。公式裁定、ルール版、カード対応の検証は M1.1 以降の作業。

### M0.4 実行結果

| 実行コマンド | 結果 |
|---|---|
| `uv lock --no-python-downloads`、`uv lock --check --no-python-downloads` | 成功。73 パッケージを解決。ロック SHA-256 は `e293c3db61c1caac4d738d9b556607de6fb428f4f7dab762c0014e8c1a96d04a`。 |
| `uv sync --locked --group dev`、`uv pip check` | 成功。CPython 3.12.10 の `.venv` に 16 パッケージ（プロジェクト込み）。依存不整合 0 件。 |
| `uv run --locked svlab --help`、`uv run --offline --locked svlab --help`、`uv run --offline --locked svlab --version` | 成功。オフラインでも起動し、版は 0.1.0。 |
| `uv run --locked pytest` | 5 件成功。初回は既存 CSV の UTF-8 BOM により台帳テスト 1 件が失敗。CSV を編集せず `utf-8-sig` で読むよう修正した。 |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .`、`uv run --locked mypy` | すべて成功。初回の Ruff の import 順エラー 1 件を修正。mypy は 5 ファイル。 |
| `uv sync --locked --dry-run --all-groups --no-install-project --no-build --no-python-downloads` | Windows で全グループのインストール計画を確認。同じコマンドに `--python-platform x86_64-manylinux_2_39` を追加し、Ubuntu 24.04 相当の wheel 選択も確認。 |
| `uv sync --locked --no-default-groups --group cards --group training --group optimization --group dashboard --no-install-project --no-build --no-python-downloads` | 一時 `UV_PROJECT_ENVIRONMENT` に 60 パッケージを導入。Windows CPU で Pydantic の JSON 検証、Gymnasium の行動空間、Torch–NumPy 変換、MaskablePPO の import、pandas、Plotly、Optuna の空 study、Streamlit の import、SQLite 3.49.1 のインメモリクエリを確認。 |
| `actionlint -no-color .github/workflows/ci.yml` | 成功。公式リリース v1.7.10 の Windows バイナリを SHA-256 照合し、一時ディレクトリで検証した。GitHub 上のジョブは未実行。 |
| `uv build --offline --no-sources --out-dir <一時出力先>` | 仮のローカル入力 6 パスを置いた一時コピーから sdist と wheel を作成し、除外を確認。`uv pip install --offline --python <一時環境のPython> <wheel>` でインストールし、リポジトリ外から `svlab --version` が成功。 |
| `git check-ignore --quiet --no-index -- <path>`、`git add --dry-run -- .`、`git status --short --branch --untracked-files=all` | 非公開パス 9 件と公開候補パス 5 件の判定が期待どおり。dry-run の対象は既存文書と M0 のソース・設定・テスト・資料のみ。 |

### 仕様レビューと残課題

- `required_mechanics` の R01–R17 は分類として粗い。同一分類に未確認の分岐が残ったまま、対応済みと判定する恐れがある。M1.1 でルール版にひも付く個別裁定 ID と、それを参照する正負テストを定義する。カード側の依存は、申告に加えて DSL・キーワードから導出した能力と照合する案を検討する。
- [CARDS.md](CARDS.md) の `CardPatch` は基準カタログハッシュと対象リビジョンを含む。[AI_EXPERIMENTS.md](AI_EXPERIMENTS.md) の短縮例にはその情報がない。M1.4 で共通スキーマを定義し、後の調整実験でも同じ型を使うと、候補の適用先と再評価条件を再現できる。
- 正当な情報以外で合法候補の順序や内部 ID が変わると、相手の非公開情報を推定できる。状態を分離する設計に加え、可視状態を固定し相手の非公開状態だけを変えるテストを M1 の観測 API 設計時に用意する。学習用の候補上限と対戦の探索予算は、合法候補数と速度を実測してから決める。
- M1.6 の追加能力を M1 の一括完了条件と読むと、対象サンプルの範囲と期限が曖昧になる。M1.1 で最初の一貫した実装対象を明記し、追加能力は必要性と裁定の確定度に沿って順次扱う。ルールの未知・未対応は台帳に残す。
- GitHub 上の CI、Ubuntu 実行、CUDA 実行、学習性能、依存ライセンスの公開レビューは未検証。正式な公開名称とライセンスは本人の決定事項。

M0 終了時に設定した次のタスクは M1.1。

## 2026-12-09 / M1.1 実績

本人が Windows で `uv run svlab`、`uv run svlab --version`（0.1.0）、`uv run --locked pytest`（5 passed in 0.91s）を確認し、M0 完了を承認した。着手前にローカル main の未コミットの作業ツリー、AGENTS、v2 仕様・ADR、既存ソース・テストを確認。`uv run --locked pytest -q` は変更前に5件成功した。

- [調査記録](M1_1_RULE_RESEARCH.md) と [版別台帳](rulings/wb-constructed-20261209-r1.csv) を作成。公式ガイド・ヘルプ・FAQ・更新告知のURLと参照項目を記録した。Web の静的表示で本文が出ない箇所は既存 Edge の一時ブラウザーでも当該項目を照合した。一時ツールはプロジェクト外の uv 環境で使用。
- [分類索引](rule_coverage.csv) から個別台帳へ接続。65件中53件を仕様化し、各件に正常例・反例を用意。12件は未確定。開発対象の実行環境で検証済みの裁定は0件。投了・体力同時0・両者敗北・運用上の打ち切りを区別する判断は研究評価にも影響する。
- 自作の [構築fixture](../data/sample/m11-survey-deck.csv) を作成。14種・40枚、1クラス＋ニュートラルのミラー用。初期対戦の必須裁定36件中6件が未確認。未確認IDと具体的な次の照合事例は調査記録に記載。
- [ADR 0002](adr/0002-headless-transitions.md) に状態・行動・イベント・効果・観測の責務、変更部分だけを複製する遷移、視点別候補、リプレイ、試合単位並列化、RL 接続と代替案を記録。処理速度・メモリの比較測定は M2。`ROADMAP.md` に M1 後半／M2 初期の簡易GUI候補と受入条件を追記。
- 変更した既存文書は README、サンプルREADME、RULES、CARDS、ARCHITECTURE、ROADMAP、PROGRESS と分類索引。追加したコードは `tests/unit/test_m11_research.py`。実行パッケージと依存ロックの変更は0件。

| コマンド（Windows、CPython 3.12.10、uv 0.10.6） | 結果 |
|---|---|
| `uv run --locked pytest` | 8件成功。既存5件と、出典・ケースの構造、依存閉包・循環、サンプルの構築条件の3件 |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 両方成功 |
| `uv run --locked mypy` | 6ファイル、問題0件 |
| `uv lock --check` | 成功、73パッケージ |
| `git status --short --branch`、`git remote` | ローカル main、コミット・リモート0件 |

M1.1 の完了範囲は根拠調査、版固定、正負ケースの設計、構築fixtureと静的な整合性検査。M1.2 は型と開始前の検証から進める。未確認裁定に依存する統合対戦、実エンジンでの106ケースの照合、GUI、学習と速度測定は後続作業。

## セッション記録テンプレート
- 日付 / タスクID / 状態:
- 変更ファイル:
- 実行したコマンドと実結果:
- ルール台帳・ADRの更新:
- 設計判断と理由:
- ブロッカー・未実施項目:
- 次の最小タスク:

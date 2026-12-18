# 進捗・設計判断 v2.0

初期記録（2026-12-09）。v2 文書を作成した時点では実装、テスト、実験は未実施。

M0・M1.1 は本人承認済み。M1.2の確認済み範囲は個別検証を完了し、3裁定は確認待ち。2026-12-11にM1.3の個別処理を実装し、残る裁定・機能を管理中。公式構築対戦の開始条件は未達。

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

## 2026-12-10 / M1.2 エンジン基盤

着手時は `main` が `origin/main` と一致し、作業ツリーはクリーン。先頭は M1.1 のコミット `ef9f21d`。 `git ls-files` で公開対象を確認し、`git check-ignore data/local/probe.json assets/local/probe.png runs/probe.json .env` で非公開パスが除外されることを確認した。追跡済みファイルを `git grep` で確認し、代表的なトークン・秘密鍵の既知パターンは0件。変更前の `uv run --locked pytest -q` は8件成功。

- `src/svwb_ai_lab/engine/` に不変の定義・個体・状態・イベント、構築と裁定依存の検証、初期配布、資源・ドロー、ターン交代と終了理由、視点別行動・イベント投影を実装した。初期試験には新規作成した果樹園fixtureを使用。観測のJSONはCLIで標準出力に表示する。
- [M1.2 エンジン基盤](M1_2_ENGINE.md) に裁定IDとテスト関数の対応、正式な開始を保留する理由、人手確認の手順を記録した。`rule_coverage.csv` の該当分類から参照できる。版別の状態は `specified` 53件、`unknown` 12件、`verified` 0件。依存入力を使った拒否テストは初期対戦で必要になる未確認6件をすべて検出した。
- ADR 0002 の部分コピーを、変更席・変更領域の不変タプルの置き換えとして実装した。個体表は横断参照の実装時に再評価する。決定番号は現時点の公開遷移で更新し、席別の非公開決定を導入する段階で分離する。
- 構築、ターン、終局、観測の単体テストとCLI統合テストを追加した。両席で相手手札・内部個体ID・隠れた山札順・乱数状態を変えた場合の観測・候補・順序・行動ID、別ドロー時の非所有席のイベントを比較した。実験・学習・公式対戦による計測件数は0件。

| 実行コマンド | 結果 |
|---|---|
| `uv run --locked pytest -q` | 29件成功（既存8件、新規21件） |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 成功、整形対象28ファイル |
| `uv run --locked mypy` | 12ファイル、問題0件 |
| `uv lock --check`、`uv pip check` | ロック73パッケージを確認。実環境16パッケージ、依存不整合0件 |
| `uv run --locked svlab engine-preview --seed 7 --seat 1` | 準備時の席1観測。手札2枚、候補0件 |
| `uv run --locked svlab engine-preview --seed 7 --seat 1 --start-turn` | 最初のターンの席1観測。手札3枚、候補2件 |
| `git diff --check` | 成功 |

基盤の受入条件は達成。ロードマップのM1.2全体は、公式の引き直し・エクストラPP・終局処理および必須裁定の確認と統合検証が残るため、チェックを保留した。M1.3では自作fixtureのカード使用・攻撃の個別ケースから、対象選択とイベント順を検証する。

## 2026-12-10 / M1.2 残存課題への対応

開始時の29件を再実行し、すべて成功した。正式ルール参照プロファイル、エンジン側の同版実装との照合、fixtureの用途制限、準備・交換・確定フェーズ、対戦結果とシミュレーション停止の型を追加した。未確認裁定に新しい根拠は追加していない。版別台帳は65件中53件 `specified`、12件 `unknown`、0件 `verified`。初回サンプルの必須36件はいずれも正式実行に必要な検証または実装が未達。公式経路と自作fixtureの違いは [M1.2 エンジン基盤](M1_2_ENGINE.md) と [ADR 0002](adr/0002-headless-transitions.md) に記録した。

- 新規の `engine/profiles.py` と [パッケージ内台帳の投影](../src/svwb_ai_lab/engine/wb-constructed-20261209-r1.csv) を追加。台帳の欠落で必須条件が消えないよう必須裁定一覧を固定し、元台帳との一致を検査する。
- `engine/rules.py`、`core.py`、`model.py`、`preview.py`、CLIを更新し、正式版の状態と拒否理由を照会できるようにした。版の不一致、実装のない検証済み宣言、カードの未対応依存、fixtureによる公式・学習・評価の開始を拒否するテストを追加した。
- `tests/unit/test_official_profile.py` を追加し、既存のエンジン単体・CLI統合テストを拡張した。引き直しの選択内容を変えても相手の観測と候補が一致すること、未決着・両席の勝利・両者敗北・引分・運用上の停止が区別されることを検証した。

| 実行コマンド | 結果 |
|---|---|
| `uv run --locked pytest -q` | 51件成功（着手時29件、新規22件） |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 成功、整形対象30ファイル |
| `uv run --locked mypy` | 14ファイル、問題0件 |
| `uv lock --check`、`uv pip check` | 73パッケージのロックを確認。実環境16パッケージ、依存不整合0件 |
| `uv run --locked svlab rules-status` | 固定値、登録実装0件、未確認12件、必須ブロッカー36件、開始不可を照会可能 |
| `uv build --offline --no-sources --out-dir <一時ディレクトリ>` | wheel と sdist を生成。wheel を一時環境にオフライン導入し、リポジトリ外で `rules-status` と `engine-preview` に成功。初回実行で `uv build` が `--locked` を受け付けなかったため、ロック検証は `uv lock --check` で別途実行 |
| `git diff --check` | 成功 |

今回の設計・拒否経路の受入条件は達成。ロードマップのM1.2全体は、公式のマリガン、エクストラPP、通常ターンと終局の正式経路・統合テストが残るため未完了。M1.3への移行を保留。

## 2026-12-10 / M1.2 個別状態遷移の実装

- 着手時の51テストは全件成功。共通必須36裁定の担当を調べた結果、M1.2が21件、M1.3以降が15件。個別受入・正式開始・M1.6統合受入を分ける案をロードマップに追記した。正式開始の必須集合と依存閉包は維持。
- `engine/transitions.py` に共有の初期配布、引き直し確定・候補個体の移動、通常PPとエクストラPP、ドロー・交代、終局の個別遷移を追加。`engine/components.py` と `rule-preview` は対象版の値と自作盤面からその遷移だけを検証する。既存の小規模fixtureは配布・PP更新・ドロー・投了の共通処理を再利用する。
- 対象版の18件を `verified` に更新し、同じ版の実装を登録した。版別台帳は65件中、検証済み18件、仕様化35件、未確認12件。共通必須の残り18件は正式開始時に検出される。未確認裁定はすべて維持。実装・テストとの対応、保留範囲、人手での確認手順は [M1.2 エンジン基盤](M1_2_ENGINE.md)。
- 表示言語の方針をAGENTS.mdとアーキテクチャに追加。今回のCLI説明・結果メッセージ・自作エラーと検証カード名を日本語化した。JSON識別子と標準引数パーサーの共通表示は段階的な対応対象。

| 実行コマンド | 結果 |
|---|---|
| `uv run --locked pytest -q tests/unit/test_basic_rulings.py` | 個別裁定の19ケースが成功 |
| `uv run --locked pytest -q` | 75件成功（既存51件、新規24件） |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .` | 成功、整形対象33ファイル |
| `uv run --locked mypy` | 17ファイル、問題0件 |
| `uv lock --check`、`uv pip check` | ロック73パッケージ、実環境16パッケージに依存不整合なし |
| `git diff --check` | 成功 |

M1.2は未完了。R02.90・R02.91・R03.91の根拠が必要な経路を保留し、M1.3へは進んでいない。

## 2026-12-11 / M1.3 カード使用・戦闘・効果の個別検証

- 本人によるM1.2のCLI確認と、R02.90・R02.91・R03.91に依存しないM1.3着手の承認を受けた。着手時点の先頭は `1053efe`、作業ツリーはクリーン。既存75件のテストは全件成功。
- `engine/battle.py`、`effects.py`、`battle_preview.py` を追加。型付きカード能力と位置指定、手札からの使用、PP支払い、フォロワー・アミュレットとスペルの領域移動、交戦、EP・SEP、限定した効果・誘発、公開範囲を実装した。非公開情報と未確定の途中状態を観測に含めない。
- 検証済み裁定を15件追加し、8件は `implemented` に留めた。R09.90を新たな未確認分岐として記録。現状は66件中、検証済み33件、部分実装8件、仕様化12件、未確認13件。正式開始の共通必須集合は36件で、ブロッカーはR02.90・R02.91・R03.91・R06.90・R07.06・R07.90・R08.90の7件。根拠、実装とテストの対応、部分実装の境界は [M1.3検証記録](M1_3_BATTLE.md) を参照。

| 実行コマンド | 結果 |
|---|---|
| `uv run --locked pytest -q` | 108件成功（既存75件、新規33件。新規は個別遷移26件とCLI7件） |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .`、`uv run --locked mypy` | 成功。Ruffの初回最終チェックで検出された未使用importを削除し再検証。mypyは21ファイル |
| `uv lock --check`、`uv pip check` | ロック73パッケージ、実環境16パッケージに依存不整合なし |
| `uv build --offline --no-sources --out-dir <一時ディレクトリ>` | sdistとwheelを生成し、wheelの一時環境から `rules-status` と `battle-preview combat` を実行。正式開始不可と7件のブロッカー、交戦の日本語ログを確認 |
| `git diff --check` | 成功 |

M1.3は未完了。複数対象・追加選択、条件付き・同時誘発、開始時の順序、進化・戦闘・効果の複合分岐を次の検証対象として保持する。

## 2026-12-12 / M1.3 残存分岐の実装・検証

- 着手時は `main` が `origin/main` の `42809af` と一致し、作業ツリーはクリーン。既存108件のテストは全件成功した（5.80秒）。`git ls-files` でローカルカード、素材、実験出力、秘密設定が追跡対象にないことと、`git check-ignore` で除外を確認した。
- 対象版 `wb-constructed / 20261209-r1` で、複数対象、必須と任意の追加選択、単独の攻撃時・交戦時能力、連鎖する誘発、消滅、終了宣言時の条件確定、潜伏・威圧の守護との相互作用、オーラのランダム対象、超進化の攻撃時効果による非致死の追加1点を検証。単発の攻撃時能力で両リーダーが同時に0になるFAQ事例も実装した。
- R05.02・R08.03・R09.02・R09.03を `verified` に変更。R06.04を `implemented`、R05.90・R06.91・R09.91を `unknown` として追加した。計70件（37 verified、6 implemented、11 specified、16 unknown）。必須36件の開始阻害は引き続き7件。実装・確認した出典・テスト対応・分岐ごとの残作業は [M1.3検証記録](M1_3_BATTLE.md) と [裁定台帳](rulings/wb-constructed-20261209-r1.csv)。
- 効果の再開には不変の継続情報を使い、公開決定番号を確定時だけ更新する。選択担当席に限定した番号で旧選択を拒否し、相手の観測・行動ID・イベントに途中結果を混ぜない。代替案と根拠は [ADR 0002](adr/0002-headless-transitions.md)。
- M1.3は未完了。手動進化・超進化、追加1点と勝敗、ドレイン、誘発順などは [通常操作による確認手順](M1_3_BATTLE.md#通常操作による追加確認) に記録した。公式確認後、該当する最小盤面の正負テストを追加してから実装と状態を更新する。リーダーバリア・直接召喚など、既知の未実装分岐も残る。M1.4への着手とGitHubへのプッシュは今回の作業範囲外。

| 実行コマンド | 結果 |
|---|---|
| `uv run --locked pytest -q` | 134件成功（既存108件、新規26件、5.04秒） |
| `uv run --locked ruff check` / `uv run --locked ruff format --check` | すべて成功。40ファイル整形済み |
| `uv run --locked mypy` | 23ソースファイル、エラーなし |
| `uv lock --check` / `uv pip check` | ロック73パッケージ、導入済み16パッケージの整合を確認 |
| `uv run --locked svlab battle-preview all --format summary` | 16件中14件成功、R06.90・R08.90の2件が想定どおり裁定確認待ち |
| `uv run --locked svlab battle-preview extra-choice --format summary` / `uv run --locked svlab battle-preview simultaneous-lethal --format summary` | 暫定選択から確定への遷移、同時致死で非ターン側勝利を個別確認 |
| `uv run --locked svlab rules-status` | 台帳70件、実行登録43件、正式開始不可として必須の7件を表示 |
| `git -c core.safecrlf=false diff --check` | 差分の空白エラーなし |

## 2026-12-13 / M1.3 確認済みの残存処理

- 開始時の先頭は `42809af`（`main`、`origin/main`）。前回のローカル差分を引き継ぎ、既存134件は5.66秒ですべて成功。非公開カード・素材・実験出力・秘密設定の追跡を対象パスと典型的な秘密鍵・トークン文字列で点検した。除外設定も確認した。コミットとプッシュは未実施。
- 対象版 `20261209-r1` の全裁定に一次担当を追加し、出典・依存・対応状態を版別台帳に保持。前回の70件を M1.2が21、M1.3が36、M1.4が3、M1.6が10に整理。新規6件はM1.3。最終は76件（verified 42、implemented 5、specified 10、unknown 19）。既存必須36件のうち7件は開始を阻害する。
- 生成の枠とPP、発動時点を指定したデッキからの直接召喚、通常の変身、リーダーのバリア、交戦中のバリア付与と消費、超進化の追加1点の予防、終了時条件、単独の能力ドローによる空山札敗北を個別に検証。R04.04・R09.04・R10.02・R15.01・R16.05を新たに `verified` とした。R15.02は同時候補過多と全体の発動順を保留した。 [検証記録](M1_3_BATTLE.md)
- 追加選択の単一確定点を明文化し、PPの再請求、古い選択の再適用、対象の付け替え、終局または未確認分岐での中途確定を防ぐテストを追加。R08.03は単発の攻撃時能力に範囲を限定し、バリアによって片側だけ致死の場合も検証した。 [ADR 0002](adr/0002-headless-transitions.md)
- M1.3は未完了。公式・実プレイの確認待ちと後続機能は [手動確認計画](M1_3_MANUAL_CHECKS.md) と [受入条件](M1_3_BATTLE.md#受入と後続工程) に記録。依存閉包に未対応を含むカードを拒否する条件で、M1.4の構造検証・取込・承認カタログは独立して進められる。 [M1.4への接続](CARDS.md#m14-への接続)

| 実行コマンド | 結果 |
|---|---|
| `uv run --locked pytest -q` | 150件成功（既存134件、新規16件、4.84秒） |
| `uv run --locked ruff check` / `uv run --locked ruff format --check` | 成功。43ファイル整形済み |
| `uv run --locked mypy` | 25ソースファイル、エラーなし |
| `uv lock --check` / `uv pip check` | ロック73パッケージ、導入済み16パッケージの整合を確認 |
| `uv run --locked svlab rules-status` | 76裁定、実装登録47件、正式対戦の開始阻害7件 |
| `uv run --locked svlab battle-preview all --format summary` | 24件中20件成功、4件は想定どおり裁定確認待ち |
| `uv run --locked svlab battle-preview clash-barrier --format summary` | バリア付与、防御側の交戦時ダメージ0、その後の相互ダメージを確認 |
| `git -c core.safecrlf=false diff --check` | 差分の空白エラーなし |

## 2026-12-17 / M1.4　ローカルカード取り込み基盤

開始時点は `main` の `89ac66a`、作業ツリーはクリーン。追跡対象の一覧、典型的な秘密鍵・トークンのパターン、非公開入力とSQLite保存先のignoreを確認した。今回の指示に従いプッシュなし。実運用の承認操作は行わず、承認試験には一時DBだけを使った。

PATH上のuv 0.13.16は指定範囲外。仮想環境のpythonを直接起動した最初の試行ではCLIがPATHになく20件失敗した。仮想環境のScriptsをPATHに入れて150件成功、さらに `uvx --offline uv@0.10.6 run --locked pytest -q --tb=no` で既存150件成功（3.97秒）。以降も指定版を使用した。Pydantic 2.14.3を候補グループから実行依存へ移した。オフラインのロック更新は配布メタデータ不足のため、`uvx --offline uv@0.10.6 lock` で更新。解決したパッケージ版に変更なし。

### 成果と受入

- `src/svwb_ai_lab/cards/` に厳密な版付きスキーマ、参照検証、型付きコンパイル、裁定依存の閉包、個別正負テスト、内容と承認対象のハッシュ、手動承認・原子的な版切替、数値パッチを実装。`cli.py` と既存の盤面表示を接続した。エンジンの正式開始条件と判定処理は変更していない。 [カード仕様](CARDS.md) · [ADR 0003](adr/0003-card-import.md)
- `data/sample/` に自作JSON計29種。工房5種と測量隊14種は自動試験成功、実験用10種は一括保留。測量隊CSVの構築40枚と照合。一時DBでの承認後も正式対戦は7件で開始拒否。外部定義と既存Python定義の状態・イベント・RNG、抽選時の乱数消費、依存漏れ・参照先保留・循環、保存済み定義と証跡の変更、SQL書込失敗時の履歴保全を検証した。
- M1.4の自作カード取込基盤と正負fixtureは受入範囲を満たした。実カードの形式別プールR01.05・06は未実装、R01.90は不明。privateは承認不可。試験未登録の能力も保留。M1.2・M1.3およびM1.4全体の完了は保留。分類索引のR17に記録を追加し、個別台帳の昇格なし。76件中 verified 42、implemented 5、specified 10、unknown 19。
- 開始阻害は R02.90、R02.91、R03.91、R06.90、R07.06、R07.90、R08.90。M1.5は独立した個別盤面のリプレイ、seed・状態ハッシュ再現、Randomの合法行動選択に条件付き移行可能。正式開始と20試合は条件充足まで保留。M1.5は未着手。

### 実行記録

以下の `uv` はすべて `uvx --offline uv@0.10.6` で実行。Windowsローカルで検証した。

| コマンド | 結果 |
|---|---|
| `uv run --locked pytest -q --tb=short` | 244件成功、6.37秒。既存150件と新規94件 |
| `uv run --locked ruff check .` / `uv run --locked ruff format --check .` | 成功、53ファイル整形済み |
| `uv run --locked mypy` | 34ファイル、エラーなし |
| `uv lock --check` / `uv pip check` | ロック73件、導入済み20件に不整合なし |
| `uv run --locked svlab rules-status` / `uv run --locked svlab battle-preview all --format summary` | 実装登録47、正式開始不可。24件中20件成功、4件が想定どおり確認待ち |
| `uv run --locked svlab cards schema` / `cards validate --file data/sample/workshop.json` / `cards list` | Schema出力、構造検証5件、実運用の承認0件 |
| `uv run --locked svlab cards import --dry-run --file data/sample/<pack>.json --format json` | workshop・surveyはtested、laboratoryはheld |
| `uv run --locked svlab cards preview --file data/sample/laboratory.json --card <id> --format json` | idea・assemble・soften・maker・sparkの手札使用に成功 |
| `git -c core.safecrlf=false diff --check` と新規ファイルの `diff --check --no-index` | 空白エラーなし |

## 2026-12-19 / M1.5　Random Agent と決定的リプレイ

自作盤面での記録と別プロセス再生を受入。正式20試合の条件は未達でM1.5全体は保留。開始時の `git status -sb` は main と origin/main が同期、`git log -1` は d4cd02ad1c2a5f803c04539a2e5bce02899f8389、`git diff` は空。前回報告の1件先行は解消されていた。コミット、push、運用カタログ承認、学習、M1.6統合は実施しない。

### 実装と判断

- `agents/random_agent.py`、`replay/`、CLIに一様選択、盤面固定、非公開JSON、行動列による再生、視点別表示、複数seed比較を追加。[ADR 0004](adr/0004-random-replay.md) に乱数の分離、版の固定、暫定選択の確定境界を記録。CLI実演は [README](../README.md) 参照。
- `engine/core.py` と `engine/battle_preview_display.py` で共通公開と本人の区別を明示。laboratoryのideaとmakerで「試験用の木人」はドロー時の private_card から席0本人への投影。表示見出しとJSONに視点を追加。両席の手札・山札・内部ID・乱数を変えた比較、選択者以外に途中経過が見えないことを `tests/unit/test_replay.py` で検査。`tests/integration/test_replay_cli.py` ではプロセス間照合、改変、欠落、書込失敗を検査。
- workshop 5種と survey 14種は取り込み検査済み・承認可能な固定サンプル。laboratory 10種は保留。リプレイ入力に使わない。承認済みDBは不要。版別裁定の昇格なし。分類索引R17に記録を追記。
- [対戦画面の設計](GUI.md)・自作SVG・ARCHITECTURE・ROADMAPを更新。Edgeで1920×1080に描画し、画面と3候補を確認。GUI依存追加なし。

### 実行記録

Windows PowerShell、CPython 3.12.10。PATHのuvは0.13.16のため、表中の `uv` は `uvx uv@0.10.6`、`svlab` は `uvx uv@0.10.6 run --locked svlab` を示す。

| コマンド | 実測結果 |
|---|---|
| `uv run --locked pytest -q --tb=short` | 前244件成功（7.02秒）、後307件成功（10.12秒）。新規63件 |
| `svlab rules-status` | 前後とも wb-constructed / 20261209-r1、76件。verified 42、implemented 5、specified 10、unknown 19。実装登録47、正式開始不可 |
| `svlab battle-preview all --format summary` | 前後とも20件成功、4件が想定どおり裁定待ち |
| `svlab cards list`、`svlab cards preview --file data/sample/laboratory.json --card idea` と `--card maker` | 運用承認0件。本人用のドロー表示を確認 |
| `svlab replay record --file runs/m15-check/demo.json --fixture choice --seed 7 --limit 12`、`svlab replay inspect --file runs/m15-check/demo.json --view research --step 3`、`svlab replay verify --file runs/m15-check/demo.json` | 16,250バイト、12手・確定10件、手数上限。全手・イベント・最終状態一致。inspectで `--view public`、`0`、`1` の各 `--step 1` を比較し、席0だけドロー名を確認 |
| `svlab replay batch --fixture workshop --seed 7 --limit 12 --count 20` | 20件すべてで記録なし・あり・一時保存後の再生が一致。17件は手数上限、seed 13・18・25はR06.90で停止 |
| `uv run --locked ruff check .`、`uv run --locked ruff format --check .`、`uv run --locked mypy` | 指摘なし、62ファイル整形済み、43ファイル型エラーなし |
| `uv lock --check`、`uv pip check` | ロック73件、導入済み20件に不整合なし |
| `git -c core.safecrlf=false diff --check`、新規12ファイルの `diff --check --no-index`、`git check-ignore runs/m15-check/demo.json runs/m15-check/battle.png` | 空白エラーなし。非公開の記録と描画確認用PNGは除外。変更対象に秘密鍵・トークン等の代表的な文字列の検出なし |

小規模計測は Core i7-13700F、直列、試合ID demo。1回の予熱後に seed 7〜26 で同じ盤面を作成し、記録なしを先に、次にハッシュ計算・JSON保存・置換込みを perf_counter で計測。全20件合計で0.076秒と0.388秒、保存合計397,566バイト。再読込・照合時間は除外。単回の短い検証で、正式対戦や学習の速度には外挿できない。

次に進めるのはGUI0の比較設計、または個別に独立した追加能力の検討。正式開始の必須36件のうち R02.90、R02.91、R03.91、R06.90、R07.06、R07.90、R08.90 が残る。対象カードの依存裁定、承認済み版、正式開始経路をそろえ、正式20試合と再現を検証するまで、M1.6の統合受入とM1の完了を保留する。

## セッション記録テンプレート
- 日付 / タスクID / 状態:
- 変更ファイル:
- 実行したコマンドと実結果:
- ルール台帳・ADRの更新:
- 設計判断と理由:
- ブロッカー・未実施項目:
- 次の最小タスク:

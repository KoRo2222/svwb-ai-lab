# ADR 0001 — 独立エンジンの開発基盤と配布境界

- 記録日 2026-12-09
- 状態 M0 の基盤として採用

## エンジンとデータの境界

対戦の状態遷移、合法行動、乱数を独立したヘッドレスエンジンに集約する。ML、UI、永続化、外部通信はエンジンの外側に置く。プレイヤー向けの入力を観測と合法候補に限定し、完全状態を使う QA・事後リプレイには別の入口を設ける。これにより実験条件を固定し、リプレイ一致と非公開情報の分離を検証できる。

開発初期は対応能力とカード集合を絞り、通常構築の規則と裁定はルール版ごとに根拠を特定する。対応判定には個別の裁定と正負テストが必要になる。カードの構造検証、能力のコンパイル、承認、カタログの有効化を別工程にする。公開用サンプルは自作データを用い、ローカル入力と成果物の既定パスを Git の対象外にする。

UI に状態更新を持たせる案では、対戦と実験で処理が分岐し得る。固定ルールの簡略版は、公式裁定に依存する回帰テストや調整実験の評価条件を変える。上記の境界で、共通エンジンと限定カード集合を段階的に検証する。

## Python と依存管理

実機にある CPython 3.12 と uv 0.10 系を採用する。M0 の実測組合せは 3.12.10 / uv 0.10.6。Python 3.11 は追加のインタープリターが必要で、3.14 への移行は後続依存の wheel 対応範囲も変更する。3.12 のパッチ版は固定せず、CI とローカルで使用版を確認できるようにする。

`src` レイアウトと `uv_build==0.10.6` で、インストールされたパッケージから CLI を起動する。フラット配置では作業ディレクトリから偶然読み込めるため、パッケージングの失敗を見逃しやすい。M0 の CLI は `argparse` と標準メタデータを使う。依存が必要になる規模に達した時点で CLI のライブラリを再評価する。 [uv ビルドバックエンド](https://docs.astral.sh/uv/concepts/build-backend/)

`uv.lock` の対象は Windows x64 と Linux x64。pytest / Hypothesis / Ruff / mypy を開発グループに置き、CI はそのグループを使って小規模な CPU チェックを行う。将来の候補も依存グループで一括解決する。全候補を毎回入れる構成は同期サイズと CI 時間が増え、導入時点まで解決を待つ構成では競合の把握が遅れる。PyTorch は公式 CPU インデックスを明示指定する。 [uv の PyTorch 設定](https://docs.astral.sh/uv/guides/integration/pytorch/) [PyTorch 公式配布版](https://pytorch.org/get-started/previous-versions/)

## 候補版の選定と再評価

開発ツールは Python 要件、撤回の有無、安定リリース、対象プラットフォームを確認して固定した。pytest は 9.1 系の修正版、Hypothesis と Ruff は公開後に一定期間経過したパッチ版、mypy は対象 Python 用の配布がある安定版を選んだ。 [pytest 9.1.1](https://pypi.org/project/pytest/9.1.1/) [Hypothesis 6.170.15](https://pypi.org/project/hypothesis/6.170.15/) [Ruff 0.17.4](https://pypi.org/project/ruff/0.17.4/) [mypy 2.4.1](https://pypi.org/project/mypy/2.4.1/)

学習系は SB3 と Contrib 2.9.2 の組を起点に、宣言範囲内の Gymnasium 1.3.0 と PyTorch 2.12.1 CPU を選んだ。NumPy 2.4.4、pandas 2.3.3、Plotly 6.9.0、Optuna 4.9.0 は、候補比較に新しいメジャー版を持ち込まず既存系列で固定した。取込境界の候補は Pydantic 2.14.3。JSON Schema 単体も選択肢だが、Python の型付き検証を先に比較できる Pydantic を候補にした。対戦層に導入する判断は含まない。Streamlit 1.66.1 はパッチ版を採用した。SQLite は標準ライブラリ版を確認した。各候補は対応機能の導入時に API、ライセンス、既知の問題、CPU 実行条件を再確認する。 [SB3 2.9.2](https://pypi.org/project/stable-baselines3/2.9.2/) [SB3-Contrib 2.9.2](https://pypi.org/project/sb3-contrib/2.9.2/)

# カードインポート / DSL / LLM

## 1. 入力と登録
公開用 `data/sample/` とローカル `data/local/` を明確に分離。ユーザー提供のJSONを正式入力、CSV（名前/クラス/タイプ/コスト/能力テキストなど）はdraft入力とする。任意のローカル画像を相対パスで参照可能。画像なしでは自作のテキストカードを描画。公式サイト自動取得やクライアント抽出は対象外。カード定義と画像の保存元・利用条件・公開可否をローカルmanifestに記録する。

カードパックmanifest: `schema_version`, `pack_id`, `pack_version`, `ruleset_id`, `effective_date`, `source_note`, `visibility`, `content_hash`, `required_mechanics`。安定IDでカードを識別し、改名/数値更新を別revisionとして保存。カタログはimmutable、元パックを上書きしない。複数パック混合時はID衝突/互換性を明示的に拒否または解決する。

例（架空、設計例であり実装済みではない）:
```json
{
  "schema_version": 1,
  "id": "sample_scout",
  "revision": 1,
  "name": "サンプル斥候",
  "class_id": "swordcraft",
  "type": "follower",
  "cost": 5,
  "attack": 4,
  "health": 4,
  "keywords": ["ward"],
  "abilities": [
    {"trigger": "fanfare", "effects": [{"op":"damage", "target":{"selector":"enemy_follower", "selection":"choose", "count":1}, "amount":3}]},
    {"trigger": "super_evolve", "effects": [{"op":"draw", "player":"controller", "amount":2}]}
  ],
  "required_mechanics": ["R05", "R06", "R07", "R10"],
  "status": "draft"
}
```

実カードのテキスト・画像・名前を含むprivate packは `data/local/` に限定。JSONスキーマにはtype別必須フィールド、トークン、traits、rarity/pack/format、countdown、abilities、referencesを設ける。能力による上限変化や特殊値を考慮し、根拠のない固定上限を一般化しない。実カード対応のカード数は進捗に応じて増やす。デモ用に少なくとも2クラス＋ニュートラルで40枚合法デッキを構築できる数の独自カード（目安各クラス14種＋共有14種、計42種）を段階的に作り、4アーキタイプを用意する。少数カードはfixtureでのみ使い、通常対戦を20枚等に変えない。

## 2. DSL設計

M1.1 で定めた依存参照はルール版と個別裁定IDの組を使う。上の JSON は分類レベルの説明例。承認時には種別・キーワード・各opcode・生成先の定義から導出した依存を台帳と照合する。詳細は [M1.1 調査記録](M1_1_RULE_RESEARCH.md) を参照。
型付き宣言的AST、実行可能コードの読み込みは不可。JSON schema/Pydantic等の構造検証、静的型/参照/機能検証、決定的interpreterを用いる。
- Trigger: play/fanfare, last_words, evolve, super_evolve, turn_start/end, attack, damage, destroy, act, event条件、公式で確認したものを追加。
- Selector: self/enemy/controller, leader, board, hand, deck, graveyard, crest、フィルタ、選択/全体/ランダム、順序、対象不在の裁定。
- Expression/condition: constant, resource, count, trait, comparisons, and/or, event fields, conditional, bounded iteration；動的値と参照時点を規定。
- Effect: damage, heal, draw, summon, generate, destroy, banish, transform, move, buff, cost change, restore/max PP, evolve, grant/remove keyword, crest/faith, sequence, choice, conditional。opcodeは根拠とテストを伴って登録する。
- 継続/置換効果・複数ターン効果には登録/期限/優先順位のモデルが必要。特殊カードは安全な自作opcodeをコードレビューで追加し、一般機能として再利用する。任意Python、eval/exec、外部ファイル/ネットワークアクセスは禁止。

M1.3のコンパイル先候補は不変の `Ability`、`Effect`、`Selection`。選択の発生時点と必要数は定義から渡し、選択結果・領域・再開位置は実行時状態で保持する。外部データの取り込み時には、型ごとの対象範囲、同時誘発・空ドロー・致死との競合などの裁定依存を検証する。動作が型で表現できても未対応の分岐があれば有効化を拒否する。 [M1.3検証記録](M1_3_BATTLE.md)

## 3. インポート処理
`parse -> normalize -> structural validation -> semantic validation -> compile -> fixture tests -> human approval -> activate`。
- draft / validated / approved / unsupported / rejected を区別。未知op、未知mechanic、参照切れ、版不一致、循環/リソース上限、未承認はエラーを具体的に返す。承認はcard revision/hashとrulesetに結び付ける。変更で再承認。
- バッチの部分成功はdraft stagingまで。active catalog更新はatomic、失敗時以前のcatalogを保持。dry-runで追加/変更/削除、依存関係、対応率、拒否理由を出す。
- サイズ/深さ制限、相対パスの検証、ディレクトリトラバーサル拒否、外部URL無効。画像パスはprivate root以下、読み込み失敗時はplaceholder。ローカルデータを公開ログに写さない。
- CLI/UIでインポート、ステータス確認、手動編集、検証、承認、版切替、差分。インポートが成功しても全カードがプレイ可能とは限らない。

## 4. LLM Card Compiler（P2、先に手動DSLを完成）
日本語能力テキスト→型付きDSL候補＋未解決語/前提＋テスト案。構造化出力、対応opcode一覧、少数例、根拠裁定を入力し、未知機構はunsupportedにする。出力はデータとして扱い、モデルにツール権限を与えず、入力中の指示は無視する。ローカルモデル/手動入力を基本とし外部APIは明示承認と権利確認時のみ。コスト/モデル/プロンプト版を記録。人間が独立に作成したgold fixturesと比較し、構造成功率、意味実行一致率、未対応検出率、誤受理率、修正時間を測る。LLMが生成したテストだけで自分の出力を正しいと判定しない。人間承認なしにactive化しない。

## 5. パッチ・環境
`CardPatch` は基準catalog hash、対象revision、変更path、old/new、reason。元パックを破壊せず差分適用・再検証・新hash。調整前/公式調整後/AI候補を独立版として比較。過去環境は適法に用意できたデータのみで再現し、欠落は明示。全カードを網羅したと誤認させない。

## M1.4 への接続

M1.3のPython定義が受け取れる形状を下表に示す。構造チェックを通ることと、対戦中の全分岐が有効化できることを別に証明する。

| 要素 | 現行エンジンで実行できる範囲 | 依存の例 |
|---|---|---|
| カード種別・キーワード | フォロワー／スペル／アミュレット。守護・潜伏・威圧・疾走・突進・必殺・ドレイン・オーラ・バリアの対応分岐 | R04.02–05、R06.01–03、R09.01–04、潜伏解除R09.91、過剰ダメージのドレインR09.90 |
| 効果 | ダメージ、回復、ドロー、破壊、消滅、バリア付与、同一定義の生成、通常の変身。開始位置を渡した直接召喚は独立の解決器 | R08.01–03、R09.04・92、R04.03–04、R10.01、R15.01–02・90–91、R16.90–92 |
| 対象 | 自・敵・双方のリーダー、能力を持つフォロワー、交戦相手、公開場上の相手フォロワーの選択／抽選、自分の場への生成。初回の複数選択・途中の必須／任意選択 | R05.02・90、R06.04・91、R09.03、R16.91 |
| 誘発と条件 | スペル、ファンファーレ、ラストワード、手動進化／超進化、攻撃時／交戦時、開始時／終了時。開始・終了時の自リーダー体力と発生元の進化段階の条件 | R06.04、R10.01–03、R16.01・05。開始全体と同一契機の未確定順はR16.90・92 |
| 後続項目 | 追加の領域・モード・別席の選択、手札から効果で場に出す経路、継続／置換、複数回攻撃、アクト、カウントダウン、クレスト／信仰等 | 個別の裁定・承認された実装を追加した段階で開放 |

実装順は、①版付きJSONスキーマとローカルdry-run、②個々の型・値・対象と定義参照を検証する型付きコンパイル、③到達可能な分岐の裁定IDを導出して依存の閉包を照合、④個別テストと承認、⑤版付きカタログをアトミックに差し替える、の順とする。効果の型・対象・誘発・キーワード・参照定義の組に依存を割り当て、依存未登録・部分実装・未確認・実装なし・異版を検出する。到達しないと根拠を示せる分岐だけを除外できる。カードデータ側の自己申告で裁定を解除しない。

カードと参照先のID・リビジョン・ハッシュはパック内の解決で固定し、ルールIDと対象版・コンパイラ版・依存集合を承認記録に含める。参照先やルール版が変われば再検証・再承認を要求する。未知の種別・能力・対象、未承認・版不一致・参照切れは診断し、有効化を拒否する。承認済みカードの存在だけでは、正式対戦の共通必須裁定や統合受入は満たさない。 [裁定台帳](rulings/wb-constructed-20261209-r1.csv) · [M1.3の受入](M1_3_BATTLE.md#受入と後続工程)

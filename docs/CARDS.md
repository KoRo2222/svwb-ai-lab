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

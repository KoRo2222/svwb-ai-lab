# M1.3 カード使用・戦闘・進化・効果

2026-12-13 更新。対象裁定版は `wb-constructed / 20261209-r1`。M1.2の R02.90・R02.91・R03.91 は確認待ち。自作盤面に対象版の設定値を使い、独立した共通エンジンで個別裁定を検証した。正式開始には共通必須36件、カードの依存閉包、承認済みカタログと正式経路が必要。

## 処理と状態の境界

- `CardDefinition` はカード種別・キーワード・型付きの誘発と効果を保持する。個体はダメージ、登場・攻撃した自ターン、進化段階、バリア消費を保持する。PP・EP・SEPを別資源とし、手動進化は自ターンの共通使用枠で管理する。
- `choices.py` と `battle.py` が公開盤面と自分の手札から候補を生成し、適用時も同じ列挙で照合する。対象は座席と場の位置で指定し、同じ効果を適用する複数対象は位置順の集合として列挙する。個体IDへの解決はエンジン内部に限る。攻撃後の進化・超進化など裁定に依存する候補は `Observation.blocked_actions` として裁定IDを表示する。
- `effects.py` は効果列を逐次処理し、異なる契機で生じた誘発を発生順に待機させる。同じ契機で複数候補が一度に成立し、優先順位の根拠がない場合は `R16.90` で停止する。破壊された個体のラストワードは、元の効果列の途中に割り込まない。
- 追加選択時は暫定状態・次の効果位置・待機キュー・イベントを不変の継続情報に保持する。選択担当席だけが暫定盤面と候補を受け取る。相手席には確定前の観測と行動IDを維持し、公開決定番号は全効果の確定時に1回だけ進む。選択担当席の `choice_step` は古い追加選択の再送を拒否するために使う。中断・投了時に暫定状態は破棄する。
- ゲームエンジンは配布後に検証用の戦闘設定を明示して使う。ドローカードは所有席だけへ、使用・交戦・公開された破壊個体は両席へ投影する。表示メッセージはCLI側で日本語にする。カードIDに固有の処理や外部ファイルの読み込みを解決器に持たせない。

## 検証済みの個別裁定

以下の15件を新たに `verified` とした。根拠URL・期待動作・元の正負ケースIDは [版別裁定台帳](rulings/wb-constructed-20261209-r1.csv)、実装登録は `engine/rules.py`。試験は `tests/unit/test_battle.py` で自作定義から対象版の設定値を使って実行する。

| ID | 実装とテストで検証した範囲 |
|---|---|
| R04.02・R04.03・R04.05 | `play_actions`、`apply_battle_action`、`Resolution.destroy_followers`。5枠目と満杯拒否、スペルの墓場移動、破壊の有無による差 |
| R05.01 | `apply_battle_action`。手札の通常プレイとPP不足の拒否 |
| R06.01〜03 | `attack_actions`、`apply_battle_action`。登場ターンと攻撃回数の制限、相互ダメージ後の破壊、アミュレットを攻撃候補から外す |
| R07.01〜05・R07.07 | `assign_evolution_points`、`evolution_actions`、`apply_battle_action`、`Resolution.damage_follower`。EP・SEPの初期値・消費、解禁、共通使用枠、数値変化、超進化個体の自ターン耐性、通常の再進化禁止。支配権移動のない範囲 |
| R09.01 | `attack_actions`。登場ターンの疾走と突進の対象差 |
| R16.01 | `Resolution.resolve`。元の効果列の途中で待機したラストワードを、元の効果が完了した後に解決 |

## 2026-12-12 の実装・正負テスト

| 裁定 | 状態とテストされた範囲 | 残る分岐 |
|---|---|---|
| R05.02 | **verified**。スペルの規定数、重複・範囲外拒否、ファンファーレの不足・対象0体を検証。実装 `battle.play_actions`、テスト `test_R05_02_exact_spell_targets_and_fanfare_with_subject_shortage` | 途中選択の別条件・別領域・独立した複数選択はR05.90、選択済み個体の消失はR16.91 |
| R07.06 | **implemented**。攻撃側の攻撃時・交戦時効果または通常交戦で攻撃対象を破壊したとき非致死1点。生存・通常進化では追加点なし。`battle._attack`、`test_R06_04_R07_06_super_destroys_enemy_with_attack_ability`、`test_R07_05_R07_06_damage_and_ability_destruction_resistance` | 追加1点が致死、別の残り効果やラストワードと競合する場合はR08.90。防御側の能力で自壊する場合はR06.91 |
| R08.03 | **verified**。単発の攻撃時能力で両者が同時に0になれば非ターン側の勝利。`Resolution.damage_leaders`、`test_R08_03_simultaneous_lethal_attack_ability_awards_nonactive_player` | 残りの効果・別の勝敗条件と競合する場合はR16.90 |
| R09.02 | **verified**。潜伏・威圧を持つ守護は無効。有効な守護があればそちらだけに攻撃可能。潜伏の攻撃と正の能力ダメージによる解除も検証。`battle.attack_actions`、`test_R09_02_stealth_or_intimidate_suppresses_ward` | 0点に置換された場合の潜伏解除はR09.91 |
| R09.03 | **verified**。オーラは相手の選択対象から除外し、ランダム候補に含める。`choices.enemy_followers` と `Resolution._effect`、`test_R05_02_R09_03_no_target_spell_and_aura`、`test_R09_03_aura_is_eligible_for_random_effects_and_randomness_is_replayable` | ランダム対象のカード別分布・対象範囲はカード能力の根拠を別途要する |
| R09.04 | **implemented**。フォロワーへの通常の正のダメージを一度だけ0にする。`Resolution.damage_follower`、`test_R09_04_barrier_applies_once_and_uncertain_super_interaction_stops` | リーダー側の耐性モデル、0ダメージ・超進化耐性との競合（R16.90） |
| R10.01 | **implemented**。手札からのファンファーレと破壊によるラストワード、消滅で墓場に加わらずラストワードが発動しないことを確認。`battle._play` と `Resolution.destroy_followers`・`_banish`、`test_R10_01_banish_does_not_trigger_last_words` | 直接召喚 R04.04、変身時の領域処理 |
| R10.02 | **implemented**。終了宣言時に体力条件を固定し、解決中に条件を満たしても追加登録しないことを確認。`effects.turn_abilities`、`test_R10_02_end_trigger_condition_uses_turn_end_snapshot` | 他の条件の型、同時誘発の順位はR16.90 |
| R10.03 | **implemented**。EPは進化時、SEPは進化時と超進化時を登録。併有時、EP処理で超進化時が発動しないことを検証。`battle._evolve` と `effects.abilities`、`test_R10_03_registration_distinguishes_ep_and_sep_without_guessing_order` | 両者が同じ個体で成立したときの順序はR16.90 |

R06.04 を新規に `implemented` とした。単独の攻撃時・交戦時能力は戦闘ダメージに先行し、防御側にも交戦時の契機がある。リーダーへの攻撃では交戦時を登録しない。複数成立、攻撃前処理で個体が場を離れる特殊分岐、交戦前の致死は各裁定で停止する。既に検証済みの R07.05 と R16.01 には、交戦時能力による超進化個体の破壊耐性と、破壊→ラストワード→別の破壊→ラストワードによるドローの回帰テストを追加した。

2026-12-12 時点は70件（verified 37、implemented 6、specified 11、unknown 16）。対象版の根拠・ケースIDは [版別裁定台帳](rulings/wb-constructed-20261209-r1.csv)、同版の実装登録は `engine/rules.py`、正負テストは `tests/unit/test_battle.py`。

## 2026-12-13 の実装・正負テスト

| 裁定 | 今回確定・検証した範囲 | 保留の境界 |
|---|---|---|
| R04.04 **verified** | 同一定義の生成は空き枠まで。超過分は場・墓場・個体採番を増やさない。 `test_R04_04_R10_01_generated_cards_only_use_open_slots_and_skip_fanfare` | 異なる候補からの選び方は能力ごとに確認 |
| R06.04 **implemented** | 単独の攻撃時・交戦時に加え、FAQにある2つの能力を順に解決する構成をR16.05として実装 | 他の複数成立順と交戦前の特殊退場（R06.91・R16.90） |
| R07.06 **implemented** | 標的の破壊で発生する1点は、相手リーダーのバリアがあれば体力1でも0になる。 `test_R07_06_R09_04_barrier_prevents_super_bonus_even_at_one_health` | 致死、ラストワード、攻撃時の残りの効果との競合（R08.90） |
| R09.04 **verified** | フォロワーとリーダーそれぞれの正の被ダメージを1回0にする。防いだダメージでドレインは回復しない。 `test_R09_04_leader_barrier_absorbs_once_without_drain_heal` | 0点・超進化耐性との適用順（R16.90）、既存バリアへの再付与（R09.92） |
| R10.01 **implemented** | 直接召喚・生成・変身でファンファーレを発動せず、変身でラストワードも発動しない。 `test_R15_01_transformation_replaces_in_place_without_inherited_state_or_triggers` など | 手札から効果で場に出す選択・移動経路 |
| R10.02 **verified** | 終了宣言時の公開盤面から、体力と指定された進化段階の条件を評価。後から条件を満たした能力を追加しない。開始時能力も発動時点を指定した検証盤面で評価した。 `test_R10_02_start_and_end_conditions_use_the_declared_board_snapshot` | 優先順（R16.90）、開始時誘発・PP・通常ドローの全体順（R16.92）、クレスト等の別領域 |
| R10.03 **implemented** | EP・SEPの登録集合、単独発火と手動進化の禁止条件の既存テストを継続 | 併有時の解決順（R16.90） |
| R15.01 **verified** | 進化前個体の通常の変身で元の場の位置を保ち、ダメージ・バリア・攻撃済み情報をリセット。通常攻撃は次の自ターンから。破壊や退場の契機を作らない | 進化済み・支配権移動済みの変身、同じターンの疾走・突進・進化との組み合わせ、古い参照はR15.90・R16.91 |
| R15.02 **implemented** | 直接召喚はデッキの個体を移動。同名は1枚まで。枠に収まる異名候補は順を抽選し、満杯ならデッキ・RNGを変えない。発動時点の再適用を拒否。 `test_R15_02_R10_01_direct_summon_moves_real_copies_with_no_pp_or_fanfare` | 空き枠を超える候補の選抜（R15.91）、ターン開始全体の順（R16.92） |
| R16.05 **verified** | 攻撃時に付与したバリアを防御側の交戦時ダメージで消費し、通常の反撃ダメージを受ける。 `test_R16_05_attack_barrier_resolves_before_defensive_clash_damage` | FAQの能力構成以外に固定順を適用しない |

R08.03 の非ターン側勝利は、単発の攻撃時能力による両リーダーの同時致死に限定した。バリアで片側だけが0なら通常の片側敗北となる。異なる契機での両側致死や効果が残る場合は保留する。R08.02は単独の能力ドローの空山札敗北を追加検証し、ターン開始時のPP・空ドロー順（R03.91）と空ドロー前後で他の効果が競合する場合を引き続き区別する。

直接召喚の検証では、カード側で宣言した自ターンの発動窓を個別に渡す。開始時の通常フローからは呼び出し順を割り当てず、直接召喚を含むデッキの統合開始はR16.92で拒否する。同名コピーの候補を使う抽選と収容可能な異名の順序を専用RNGで再現する。空き枠不足時の公式分布を再現した保証はない。 [公式ヘルプ](https://shadowverse-wb.com/ja/help?tab=tab0) · [公式FAQ](https://shadowverse-wb.com/ja/usersupport/?tab=2)

全76件（verified 42、implemented 5、specified 10、unknown 19）。全行に一次担当を追加した。前回の70件は M1.2が21、M1.3が36、M1.4が3、M1.6が10。追加6件はM1.3。正式開始を阻害する7件は R02.90・R02.91・R03.91・R06.90・R07.06・R07.90・R08.90。 [版別裁定台帳](rulings/wb-constructed-20261209-r1.csv)

## 公式資料の照合と保留

2026-12-12 に公式ヘルプ、対戦ガイド、FAQ、公式のお知らせを照合。今回の根拠は対象版に関する既存記録と整合した公開説明に限る。お知らせから対象版の疑問を解消する根拠は得られなかった。公開ヘルプ・FAQは継続更新されるため、記載だけから過去版固有の挙動は断定できない。 [公式ヘルプ](https://shadowverse-wb.com/ja/help?tab=tab0) · [公式対戦ガイド](https://shadowverse-wb.com/ja/system/cardbattle/battle/) · [公式FAQ](https://shadowverse-wb.com/ja/usersupport/?tab=2) · [公式お知らせ](https://shadowverse-wb.com/ja/news/)

- ヘルプは、攻撃時・交戦時能力と相互ダメージの先後、超進化個体の自ターン中の耐性、攻撃中に能力で破壊した場合にも1点が入ることを説明している。1点と致死・ラストワード・能力の残りの順は R08.90 に残した。 [公式ヘルプ](https://shadowverse-wb.com/ja/help?tab=tab0) · [超進化のFAQ](https://shadowverse-wb.com/ja/usersupport/?tab=3)
- 進化・超進化の解禁ターンとEP・SEP共通枠は確認できる。攻撃後に手動進化・超進化を選択できるかと、強化後の攻撃権は確認できなかった（R06.90）。通常進化済み個体への通常進化禁止の説明は、後日のSEP使用可否（R07.90）の根拠とはしない。旧 `leader` 出力では確認待ちの候補を列挙していなかった。現在は `post-attack` と `leader` の両方で裁定IDつきの候補を表示する。 [公式ヘルプ](https://shadowverse-wb.com/ja/help?tab=tab0) · [公式対戦ガイド](https://shadowverse-wb.com/ja/system/cardbattle/battle/)
- FAQは終了宣言時の発火条件確定、一連の能力への割り込み禁止、SEPで進化時能力も働くことを記載している。R16.90の一般優先順位、R16.91の対象消失時、R16.92の開始誘発とPP・ドローの一般順は保留した。開始時能力はタイミングを指定した単独検証盤面で実行できる。 [公式FAQ](https://shadowverse-wb.com/ja/usersupport/?tab=2)
- FAQの同時致死例を確認し、単発の攻撃時能力で両者が同時に0になると非ターン側の勝利とする。戦闘ダメージへ進む前に終局する。 [公式FAQ「お互いのリーダーの体力が0になった場合」](https://shadowverse-wb.com/ja/usersupport/?tab=2)
- ドレインの回復量（R09.90）、0点での潜伏解除（R09.91）、追加選択の例外（R05.90）、戦闘前の特殊な退場・破壊帰属（R06.91）は確認待ち。M1.2のR02.90・R02.91・R03.91も状態を維持した。空山札での能力ドローと、残りの効果と競合する同時致死も保留する。 [公式ヘルプ](https://shadowverse-wb.com/ja/help?tab=tab0) · [公式FAQ](https://shadowverse-wb.com/ja/usersupport/?tab=1)

### 通常操作による追加確認

ルーム対戦などで対戦相手と協力し、クライアント版、カード本文の対象版、先後・ターン、操作前後の状態と公式リプレイ／バトルログの順を記録する。

| ID | 盤面・操作 | 記録する結果 |
|---|---|---|
| R06.90 | SEP解禁後、EP・SEPが残り、そのターンにいずれも使っていない状態で、前のターンからいる進化前の能力なしフォロワーでリーダーを攻撃。別々の試合で同じ条件からEPとSEPを選ぶ | ボタンが有効か、同個体を選べるか。使用できた場合に残存フォロワーまたはリーダーへの再攻撃が可能か |
| R07.90 | 前の自ターンにEPで通常進化した個体を生存させる。次のSEP解禁済み自ターンにその個体はまだ攻撃していない状態で、SEPを使って個体を選ぶ | 進化前個体との候補の差、SEP消費と能力の発火の有無 |
| R08.90 | 超進化した個体で破壊可能な敵フォロワーを攻撃。相手のリーダー体力を1にし、対象が能力なしの場合とリーダー回復のラストワードを持つ場合を比較。体力2以上でも対照を取る | 追加1点、ラストワード、回復、終局表示の順。攻撃側に攻撃中の破壊能力がある場合は別試行 |
| R09.90 | 自リーダーの不足体力を5以上にし、攻撃力5のドレイン持ちで残り体力2のバリアなしフォロワーを攻撃。体力5以上の対象でも比較 | 回復量が2か5か、リーダー体力の実差分 |
| R09.91 | 潜伏持ちのダメージ能力を、非選択でバリア持ちフォロワーに当てる。攻撃はせず、バリアなしでも同様に操作 | 実ダメージ0と正のダメージそれぞれで潜伏が残るか |
| R05.90・R06.91・R16.91 | 前半の効果が盤面を変えるカードを使い、後半に必須選択する場合や選択済みの対象が消えた場合を比較する。攻撃時効果で攻撃側が退場・または交戦相手を消滅できるカードがあれば別試行 | 再選択・スキップ・残り効果の順、通常交戦や追加1点が発生したか |
| R16.90・R16.92 | 複数の異なる進化時／超進化時／交戦時／終了時能力で、発火順を区別できるログを作る。場に出した順と攻守を入れ替える。開始時は手札変更や効果ドローと通常ドロー・PP更新が識別できる盤面を使う | 宣言・解決・新規誘発・通常ドローの前後。分かった順序を当該カードと条件に限定して記録 |
| R02.90・R02.91・R03.91 | [M1.2の確認手順](M1_2_ENGINE.md#公式ゲームの通常操作で追加確認する場合) を参照。空ドローでは前ターンにPPを残さず、通常のPP回復が表示されるか比較する | 再ドローまでの回数、相手側UIに表示される引き直し情報、PP表示の変更と空ドロー終局の順 |

有限回の観測でマリガンやランダム選択の分布全体、すべての誘発の優先規則は確定できない。終局画面やログに省略された内部状態は判定材料にしない。複数裁定の同一試合での組み合わせと記録項目は [手動確認計画](M1_3_MANUAL_CHECKS.md) を参照。

## 受入と後続工程

| 完了条件 | 判定 |
|---|---|
| フォロワー／スペル／アミュレットの通常プレイ、資源、枠、領域 | 対応範囲を検証済み |
| 攻撃・基本キーワード・進化・超進化 | 通常範囲を検証済み。攻撃後の進化・再攻撃、進化済みのSEP、競合順は確認待ち |
| 複数対象・追加選択 | 使用時の公開盤面選択を検証済み。追加選択は手番席と公開盤面の型を検証。別席選択・ターン／交戦中の選択再開・別領域と対象消失は保留 |
| 効果、死亡、終局の順 | 単独誘発と連鎖、消滅、非致死の超進化1点を検証済み。同時誘発、混在する致死と開始順、一部の領域操作は保留 |
| 対応裁定のみ実行、安全性 | 不正・未確認で停止、乱数・観測・イベントと決定番号の非干渉、同じ入力での再現を検証済み |

| 区分 | 次の判定 |
|---|---|
| A 確認済みのM1.3担当 | 公開盤面の通常戦闘・領域移動・選択の独立分岐を検証。リーダーバリア、台帳上の通常の変身、指定時点の直接召喚、確認済みの誘発順も個別で実行できる |
| B 公式・実プレイの確認待ち | 攻撃後の進化・超進化と再攻撃、通常進化済みへのSEP、超進化1点と致死、バリアと無効化の競合、選択対象の消失、直接召喚やターンの未確定順序を保留 |
| C 後続機能 | M1.4の版付きスキーマ・カタログ・依存検証、M1.5のリプレイ、M1.6の手札からの直接配置・カウントダウン・クレスト等。能力型と検証結果に応じて提供範囲を決める |
| D 対戦全体の受入 | 正式開始と勝敗・リプレイまでの一貫検証は必須裁定、承認済みカタログ、正式経路が揃ってから実施 |

M1.3は未完了。M1.4の独立したスキーマ、ローカル取り込み、対応済みノードへのコンパイル、承認台帳には**条件付きで移行可能**。未確認・部分対応に到達するカードの有効化を拒否し、正式開始要件を適用する。 [M1.4への接続](CARDS.md#m14-への接続)

## 動作確認

```console
uv run --locked svlab battle-preview play
uv run --locked svlab battle-preview combat
uv run --locked svlab battle-preview leader
uv run --locked svlab battle-preview evolve
uv run --locked svlab battle-preview super-evolve
uv run --locked svlab battle-preview keyword
uv run --locked svlab battle-preview effect
uv run --locked svlab battle-preview all --format summary
uv run --locked svlab battle-preview extra-choice --format summary
uv run --locked svlab battle-preview super-combat --format summary
uv run --locked svlab battle-preview super-ability --format summary
uv run --locked svlab battle-preview super-lethal --format summary
uv run --locked svlab battle-preview post-attack --format summary
uv run --locked svlab battle-preview keyword-options --format summary
uv run --locked svlab battle-preview simultaneous-lethal --format summary
uv run --locked svlab battle-preview direct-summon --format summary
uv run --locked svlab battle-preview transform --format summary
uv run --locked svlab battle-preview clash-barrier --format summary
uv run --locked svlab battle-preview super-barrier --format summary
```

自作盤面と共通実装で動作する。JSONが既定。`--format summary` で行動の前後、追加選択中、資源・手札・盤面、選べる行動、停止理由、日本語ログを表示する。`all` では成功・失敗・裁定確認待ちを一覧表示し、失敗があると非ゼロで終了する。

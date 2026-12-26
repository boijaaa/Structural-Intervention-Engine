# Structural Intervention Engine (SIE)

[![test](https://github.com/boijaaa/Structural-Intervention-Engine/actions/workflows/test.yml/badge.svg)](https://github.com/boijaaa/Structural-Intervention-Engine/actions/workflows/test.yml)

**「次に何を変えると、新しい展開が起きるか」を探す道具です。**

登場人物の気持ち、チームの状況、コードベースの状態などを、
「変数（0〜1）」と「影響の矢印（＋/−）」としてJSONに書きます。
SIEは変えられる候補を全部試算して、波及を予測し、
**まだ見たことのない変化を起こす順**に提案します。
新しい変化が出なくなったら自分で止まります。
1〜5で「面白かったか」を付けると、あなたの好みを学びます。

Python 3.10以上、外部ライブラリ・APIキー・通信は不要です。

## 何に使えるか

| 使い方 | 例 | 同梱の例 |
|---|---|---|
| **物語・プロット設計** | 「褒める」「突き放す」のどちらを先にすると、主人公が調べ始めて仕事が回らなくなるか。動機の連鎖を試す | `examples/feedback.json` |
| **チーム・開発の what-if** | 最適化を急ぐと技術的負債はどこまで増えるか。「負債との結びつきを切る」手は効くか | `examples/domain_transfer.json` |
| **AIへの指示の分析（研究）** | 創作AIに出した指示の列を「状態→介入→結果」に符号化し、どの指示が展開を動かしたかを調べる | `examples/operator_and_mark.json`（`python -m sie.beats examples/operator_and_mark.json`） |
| **システム思考の授業・ワークショップ** | 因果ループ図を描いたあと、「どこを押すと全体が動くか（レバレッジポイント）」を候補つきで議論する | 自作のJSON |

## 30秒で試す

```sh
python -m sie.sesm examples/domain_transfer.json
```

```
実行 accelerate 新規性 1.0 予測値 0.441
実行 decouple_debt 新規性 1.0 予測値 0.368
実行 optimization_pressure:-0.25 新規性 0.889 予測値 0.32
実行 couple_reduce_debt 新規性 0.636 予測値 0.169
実行 optimization_pressure:-0.25 新規性 0.571 予測値 0.012
保留 optimization_pressure:+0.25 新規性 0.125 予測値 -0.176
exploration_saturated 学習件数 0
```

「最適化を急ぐ」→「負債との結びつきを切る」→……と、構造の違う手を順に試し、
新しさが尽きたところで止まっています。
`optimization_pressure:-0.25` は2回出てきますが、そのつど直前の状態が違うため、
起きる変化の形（構造パターン）も別のものです。同じ変化の繰り返しではありません。
各候補のスコア内訳と波及の過程は `trace.json` に残ります。

> 評価ログの形式が v0.3.0 で変わりました。古い `ratings.jsonl` も読み込めますが、
> なくなった特徴量（`bias` など）の学習は捨てられ、残る特徴量（各指標と新規性）の学習だけが
> 古い計算のまま引き継がれます。評価は取り直してください。

## ほかのやり方との比較

```sh
python -m benchmarks.compare examples/explore.json examples/domain_transfer.json examples/feedback.json
```

同じ例で、見つけた構造パターンの種類と、すでに見た変化に使った無駄な手を数えます（上限8手）。

| 例 | やり方 | 手数 | 見つけた種類 | 無駄な手 |
|---|---|---|---|---|
| domain_transfer | sie.sesm（停止ルールあり） | 5 | 5 | 0 |
| domain_transfer | sie.cli（v0.1の固定スコア、停止ルールあり） | 3 | 3 | 0 |
| feedback | sie.sesm（停止ルールあり） | 5 | 5 | 0 |
| feedback | sie.cli（v0.1の固定スコア、停止ルールあり） | 8 | 6 | 2 |

止まらずに8手打たせると、sie.sesm の見つける種類は v0.1 の固定スコアと同じか少し下です
（domain_transfer で6対7）。固定の優先順・波及が最大の手・ランダムよりは多く見つけます。
sie.sesm の強みは、たくさん見つけることより、**無駄打ちせずに、見つけ終わったところで止まること**です。
全部の結果はスクリプトの出力で確認できます。

## 気分を回しながら探す（sie.cyclic）

sie.sesm は、毎回いちばん点の高い手を1つ選びます。
sie.cyclic は、その上に「気分の極」の層を足したものです。気分は1つに固定されず、入れ替わりながら手を選びます。

```sh
python -m sie.cyclic examples/domain_transfer.json --seed 3
python -m sie.cyclic examples/operator_and_mark.json --beat 30
```

1手ごとの流れ:

1. **極を自動で取り出す。** 変化の形（どの変数が上がり、どれが下がったか）が似ているもの同士をつなぎ、つながったかたまり1つを極1つにします。人物ごとに分けて取り出します
2. **極をくじで引く。** 引いた極の中で、構造的に新しい手のうち点が一番高い手を打ちます
3. **極の重み P を動かす。** 引いた極が少し強まり、回転で別の極が前に出て、強くなりすぎた極は抑えられます。極は P の大きい順に輪に並べ、隣どうしで均します。輪は毎手並べ替えます
4. **閉じる手を外す。** `pairs`（思い込みと実際）の差を一気に縮める手は、打つ前に候補から外します。ゆっくり縮んだときは、極の重みを平らに戻します
5. **止まる。** どの極にも、構造的に新しい手が残っていなければ止まります

P の動かし方は、作者の別の研究 Controlled Reinforced Selection Dynamics（回転、強化、偏りの戻し、免疫、ヒステリシス、群れの同期）を、Rotating Sushi Dynamics の順番で使っています。

`examples/operator_and_mark.json` の30番の直前から始めると、極は8つ取れます（aに3つ、bに5つ）。
極の層だけを400手回すと、8つとも一度は先頭に来て、先頭の入れ替わりは60回前後でした（seed 0〜2）。

輪を P の順に並べ替える場合と、並べ替えない場合も比べました（seed 0〜19の平均）。

| 輪 | 最下位の極の重み | 先頭の入れ替わり |
|---|---|---|
| 並べ替える | 0.0074 | 65回 |
| 並べ替えない | 0.0070 | 50回 |

最下位の極が戻ってくる効果はほとんどありません。変わるのは入れ替わりの多さです。

くじを使うので、`--seed` が同じなら同じ結果、違えば違う結果になります。
これは手で書いたグラフを探るための仕組みで、人の気分を測ったり予測したりするものではありません。

## 月の満ち欠けで気分を動かす（sie.lunation）

Lunation Engine は、sie.cyclic の「気分の回し方」だけを差し替えたものです。
回転は強くなった気分をじわじわ抑えます。こちらは積むだけ積んで、一度に流します。

```sh
python -m sie.lunation examples/operator_and_mark.json --beat 30
```

1手を2日と数え、1周はだいたい28日です。長さは毎回ゆらぎます（21〜35日）。

1. **新月**：溜まった重みを流して、平らに近づけます。前の主役は弱めて始めます
2. **上弦**：いくつもの極が育って、差が開いていきます
3. **満月**：いちばん育った極が1つ、主役に決まります
4. **下弦**：主役が居座ります。山なりに強まり、最後は落ちて次の新月へ移ります

話が閉じはじめたときは、予定を待たずに新月へ戻ります。

`examples/operator_and_mark.json` の30番の直前から12手、seed 0〜59 の平均です。
「くじ」は、極の重みを動かさずに均等に引いた場合です。

| 気分の回し方 | 訪れた極 | 同じ極が続く割合 |
|---|---|---|
| sie.cyclic（回転） | 4.4 | 24% |
| くじ | 5.6 | 14% |
| sie.lunation（月） | 5.4 | 26% |

月は、くじと同じくらい散らばりながら、回転と同じくらい居座ります。
見つける変化の種類は増えません。極が2つしかない小さな例では、1周する前に新しい手が尽きるので差は出ません。
比べた大きい例は1つだけです。

## 相手の返事を入れる（--reply）

ふだんのSIEは、自分の予測を次の手の出発点にします。`--reply` を付けると、手を選ぶたびに止まって、
相手（LLMなど）に投げた結果を聞きます。答えた変化が、予測の代わりに次の出発点になります。

```sh
python -m sie.cyclic examples/operator_and_mark.json --beat 30 --reply
python -m sie.lunation examples/operator_and_mark.json --beat 30 --reply
python -m sie.sesm examples/domain_transfer.json --reply
```

| 入力 | 意味 |
|---|---|
| `b.lack+2 b.expectation-1` | 動いた変数と、向きと大きさ |
| `b.lack+2 # 拾った言葉` | `#` の後ろは、次の手のときにもう一度見せる |
| `0` | 何も動かなかった |
| Enter | 返事なし（予測のまま進む） |
| `q` | 終了 |

- 大きさは、SIEのケースなら 0〜1 の幅、`--beat` なら元の目盛り（多くは0〜10）です
- 予測どおりに動かなかった変数は `missed`、予測になかった動きは `extra` として結果に残ります。0.05（0〜10の目盛りで0.5）より小さい予測は数えません
- 試した変化と、実際に起きた変化の両方を「見たことがある」として覚えます
- 返事は `replies.jsonl` に残り、同じ条件で動かすと続きから再開します。別名は `--reply-log`
- 返事の文章から変化を読み取るのは人です。`--rate` とは一緒に使えません。sie.cli にはありません

### 穴を空ける（--blank）

言わずに空けておいてもいい変数を選ぶと、SIEは普通の手に加えて「同じ手だけれど、そこは言わない」版も候補にします。

```sh
python -m sie.cyclic examples/operator_and_mark.json --beat 30 --reply --blank a.sincerity b.readiness
```

`a.withhold ?b.readiness` は、「a.withhold をするが、b.readiness のことは言わない」という手です。

1. **空ける。** その変数の不確かさを上げます（`observe` の逆）。穴には予測がないので、`missed` や `extra` には数えません
2. **待つ。** 相手が埋めるまで、その変数を自分から動かす手は控えます
3. **埋まる。** 返事にその変数が出てきたら、相手が埋めたとみなして穴を閉じ、`filled` に残します。触れたけれど動いていないなら `b.readiness+0` と書きます
4. **また空ける。** 埋まった所は、別の手と組み合わせて空け直せます。すでに見た組み合わせは新しさがないので選びません

穴の点は、「そこが埋まったら全体がどれだけ動くか」（波及の大きさ）に `opening`（既定 .15）を掛けたものです。
構造の新しさにも「どこを空けたか」が入ります。`--reply` なしでも空けられますが、埋める相手がいないので空いたままです。

ケースのJSONに `"holes": ["変数", ...]` と書いても同じです。手ごとに決めるなら、`actions` に
`"blank": {"変数": 1}` を書けます。固定（locked）の変数は、相手が埋められないので穴にできません。
`--reply` では、はじめから不確かさが0.5以上の変数も穴として扱います。

### 手のひら返し（--flip）

同じ所を動かし続けて溜めてから、急に逆を向く手です。優しくして期待を上げてから突き放す、冷たくし続けてから急に褒める、のどちらもできます。

```sh
python -m sie.cyclic examples/operator_and_mark.json --beat 30 --reply --flip b.expectation b.lack
```

1. **溜める。** 選んだ変数が、始めてからどれだけ動いたかを覚えておきます。途中で逆に動けば、その分は減ります
2. **返す。** 0.2（0〜10の目盛りで2）以上溜まると、溜まった分をまるごと逆へ動かす手が候補に入ります。点は、溜まった分 × 0.5 だけ高くなります
3. **空になる。** 返したら、そこから溜め直しです。続けては返せません

- 返せるのは、相手から見える側だけです。`pairs` の「実際」の側（本心など）は指定できません。ひっくり返るのは態度だけで、中身は変わらないからです
- 思い込みと実際の差を一気に縮める返し方は、sie.cyclic と sie.lunation では「閉じる手」として外れます
- 溜まるのは、その実行の中で動いた分だけです。`--beat` より前の分は数えません
- 0.2 と 0.5 は仮の値です。ケースのJSONに `"flips": ["変数", ...]` と書いても同じです

### 一つだけ変えて打ち比べる（sie.recast）

同じ一手を、一つだけ変えた「版」で打ち、**そこにしか出なかった変化**を拾います。平均はとりません。

```sh
python -m sie.recast examples/domain_transfer.json --move accelerate
python -m sie.recast examples/operator_and_mark.json --beat 30 --move a.warm --reply --say 主語なし 私が 私たちが 英語
```

| 変えるところ | 指定 | SIEの計算だけで差が出るか |
|---|---|---|
| 矢印を1本切る | `--cut 元,先`（書かなければ全部） | 出る |
| 同じことを別の人物にする | `--cast`（`a.x` と `b.x` のように同じ名前の変数があるとき） | 出る |
| ある変数のことを伏せる | `--blank 変数` | 出ない。`--reply` が要る |
| 投げる言葉だけ変える | `--say 名前 名前 …` | 出ない。`--reply` が要る |

- どの版も同じ状態から始まり、ほかの版の返事は見せません。相手がLLMなら、版ごとに新しい会話で投げてください
- 「ここだけ」はその版にしか出なかった変化、「ここだけ出ない」はほかの全部に出てその版だけ出なかった変化です
- 比べるのは変数と向きだけで、大きさは見ません。返事のなかった版は比べる相手から外します
- 1回ずつの比べ方なので、たまたまの差も混ざります。気になった版はもう一度投げて確かめてください
- 結果は `recast_trace.json`、返事は `replies-recast.jsonl` に残ります

### 番号ごとの返事

`sie.beats` のデータでは、番号ごとの `generated` に返事を書けます。

```json
"generated": {"by": "モデル名", "actual": {"b.lack": 2}, "words": "拾った言葉"}
```

`--generated` を付けると、返事のある番号は、符号化した実際の変化の代わりに返事を使います。
`words` は引用と同じ扱いで、`--split` で公開用のデータから外れます。

## できないこと

- 文章から自動でグラフを作ること（グラフは人が書きます）
- 実在の人物の心理を推定すること（設定した仮説の動作確認です）
- データから因果関係を発見すること（因果推論なら DoWhy や pgmpy を使ってください）

## 似ている道具との違い

| 道具 | 得意なこと | SIEとの違い |
|---|---|---|
| FCMpy（ファジィ認知マップ） | 符号付きグラフの波及と what-if | 「次に何を試すか」を自分で探さない |
| PySD（システムダイナミクス） | 決めたシナリオの時間発展 | 候補の順位付け・新規性・停止がない |
| DoWhy / pgmpy | データからの介入効果の推定 | 手で書いた仮説を探索する道具ではない |

## English summary

SIE answers *"what should I change next?"* in a hand-built signed causal graph.
It ranks candidate changes (nudge a variable, add/remove a link, reweight what matters),
simulates bounded ripple effects, prefers changes whose structural pattern is new
(Jaccard novelty), respects locked/protected variables, and stops when exploration
is saturated. Optional 1–5 ratings tune the ranking with normalized LMS.
Use it for plot design, team or codebase what-if analysis, and coding sequences
of instructions to generative AI. Stdlib only.
`sie.cyclic` adds a layer of automatically extracted poles (clusters of similar
change patterns per agent) whose weights rotate under Controlled Reinforced
Selection Dynamics; moves that would close a belief–truth gap are cut, and it
stops when no pole has a structurally new move left.
`sie.lunation` (Lunation Engine) swaps that rotation for a moon-like cycle:
weights build up, one pole leads, and everything is flushed at the new moon.

## 関連リポジトリ

SIEは「次に何を変えるか」の層です。観測側の層として次のリポジトリと組み合わせる予定です。

- [residual-processing-variables](https://github.com/boijaaa/residual-processing-variables)（RPV）
- [hoho-consciousness-engine](https://github.com/boijaaa/hoho-consciousness-engine)
- [truth-saying-engine](https://github.com/boijaaa/truth-saying-engine)
- [strategic-non-representation](https://github.com/boijaaa/omission-observatory/tree/main/strategic-non-representation)（SNR）
- [omission-dependent-consistency](https://github.com/boijaaa/omission-observatory/tree/main/omission-dependent-consistency)（ODC）

---

# 詳しい仕様
## v0.2.0 探索と評価学習

Python 3.10以上。外部ライブラリ、通信、APIキーは不要です。展開後、この README と同じフォルダで実行してください。Windows は demo.bat でも起動できます。

    python -m sie.sesm
    python -m sie.sesm --rate
    python -m sie.sesm examples/domain_transfer.json --budget 20 --patience 3
    python -m unittest discover -s tests

初回は trace.json の各候補の予測値、採択した操作、変化の前後、構造パターンを確認します。出力は毎回上書きします。別名保存は --output run2.json です。

--rate では結果を見て、1（既知で面白くない）から5（発見が大きい）で評価します。Enter は学習保留、q は手動終了。評価だけを ratings.jsonl に追記します。次回は自動実行でも同じファイルを先頭から読み直して補正係数を復元します。未学習の対照実験には --log fresh.jsonl のように未使用名を指定してください。構造の記憶は各実行ごとに初期化します。

### 計算の読み方

1. 従来の制約付き候補に対して状態遷移をシミュレーションします。locked は固定、protected は逸脱に対する減点です。
2. 変数の増減方向、同時に変化した変数間の符号付き辺、辺や解釈の更新を集合にします。過去との最大 Jaccard 類似度を1から引くと構造的新規性 N です。操作名と増減量の違いは無視します。変数名の同義語は手動統一が必要です。同時変化だけで実世界の因果は立証できません。
3. 旧スコアに 0.4N − 0.25(1−N) を加えたものを基準値とします。そこに、特徴量（各指標、N、操作の組み合わせ）の線形補正を ±0.3 で頭打ちにし、N を掛けて足します。すでに見た構造の手は、好みでも勝てません。評価1〜5を −1〜1 に変換し、正規化最小平均二乗法で補正係数を更新します。予測値は確率ではありません。
4. 補正前の基準値の最高が --threshold（既定0.15）未満で --patience（既定2）回続くと最後の候補は実行せず exploration_saturated を返します。猶予中は、構造が新しい（新規性が0より大きい）候補だけを実行し、そういう候補がなければその回は見送ります（保留）。候補なし、予算切れ、手動終了は別記録です。評価は候補の順番を並べ替えるだけで、止まる時期は変えません。終了条件は手動設定です。

### 怖さで下がる手（guard）

反応が返ってくる手ほど、怖いときに点が下がります。手そのものは消えません。

    点数 = 元の点数 − threat × habit × echo

- `echo`（手ごと、0〜1）: 反応の返りやすさ。読むだけなら0、直接聞くなら1
- `guard.threat`: いまの怖さ / `guard.habit`: 避ける癖の強さ
- `guard.echo`: 自動で作られる増減の手に使う、変数ごとの反応の返りやすさ

`guard` がなければ計算は以前と同じです。threat と habit は実行中は変わらず、手で書いた値です。
打ち切り前の猶予中は、怖さの下げ幅が `--threshold` 以上の手を実行しません。
下がった手と下げ幅は trace.json の `lowered` に残ります。例は examples/quiet_watch.json。
sie.cli（固定スコア版）には効きません。

### 実験上の限界

examples/explore.json は承認の増加から調査と負担への波及だけをモデル化した仮想例です。線形なので承認を減らすと調査も減ります。落胆から仕事への集中という別経路は未実装です。本人の評価は同梱していません。入力は手作りのグラフで、自然言語からの抽出や本人の次の指示の模倣は行いません。学習するのは候補の評価補正です。係数と閾値は実験用の初期値です。

以下は従来の固定スコア版の仕様です。sie.cli では学習を使いません。


Experimental **selective exploration in constrained structural space**.
SIE ranks candidate interventions, predicts bounded changes in an explicit
causal graph, and iterates over those predictions. It is a research prototype,
not a validated model of a person's cognition or an autonomous causal discovery system.

## 日本語

既存のRPV等が「何に注目するか」を評価するのに対し、SIEは
「次に何を変化させるか」を探索します。分野固有の語彙を
エンジン本体に埋め込まず、外部JSONで初期状態・制約・関係を定義します。

### 実行（Python 3.10以上、外部依存なし）

リポジトリのルートで実行:

```sh
python -m sie.cli examples/feedback.json --budget 3 --output result.json
python -m sie.cli examples/domain_transfer.json --budget 3
python -m unittest discover -s tests -v
```

オプション: `--manual-only` は指定候補のみ、`--step` は自動候補の変化量、
`--threshold` は最低スコア、`--budget` は探索回数上限。
Windows PowerShellでも同じコマンドで実行できます。

### 操作の対応

| 抽象操作 | 現在の実装 |
|---|---|
| 分離 | 個別変数として表現、既存エッジをdisconnect |
| 接続 | connectで有向エッジを追加・重み変更 |
| 介入 | deltasで状態変化、observeで不確実性低下の仮定 |
| 伝播 | 前ラウンドの実現変化量を有向グラフで伝播 |
| 再帰 | 有限ホライズン内の循環、選択後の状態を次の探索へ反映 |
| 再構成 | reframeで変化の評価優先度を変更（上位グラフの自動誘導ではない） |

状態変数は[0,1]、エッジは[-1,1]の符号付き重み。
名前空間（例: agentA.goal、agentB.goal）を使えば主体別の状態を
表現できますが、主体の信念や効用は自動推論しません。
直接介入可能な変数は操作者が限定できます。lockedは直接変更を拒否し、
伝播でも固定されます。protectedはソフト制約で、初期状態からの
最終変化をペナルティ化します。

### 評価関数

score = .25 N + .15 I + .25 P - .25 (1-H) - .10 C - .20 R

- N: 過去状態との最小距離（状態、グラフ重み、評価枠、不確実性）
- I: 指定された不確実性低下の平均。観察の有効性は実測していない
- P: 介入軌跡の最大変化平均と評価枠で重み付けした最終変化平均の平均
- H: protected変数の初期状態に対する保持度
- C: 事前に指定された介入コスト
- R: 同一操作署名の過去実行回数 n / (1+n)

穴を空ける手（`blank`）には、このほかに .15 × 穴の波及の大きさ が足されます。

重みは暫定値で、心理測定で得た係数ではありません。
探索は貪欲1ステップ選択で、候補を数段先まで比較しません。
スコアが最低値未満、候補なし、予算枯渇で終了します。
評価時の予測は実行状態を書き換えません。出力には全候補の順序、
スコア内訳、拒否理由、採用結果、伝播過程を残します。

### ケーススタディ

feedback.jsonは小説指示9–15を手動抽象化したケース。
肯定と拒絶が別々の動機を経由して同じ調査変数に作用し、
業務負荷へ波及します。双方の介入を初期状態から独立に予測すると、
調査 0.300→0.529、業務負荷 0.200→0.365、職務コミットメント 0.900固定。
これは設定した因果仮説の動作検証であり、実際の人物心理の推定ではありません。
domain_transfer.jsonはソフトウェア最適化・技術的負債を題材に同じコードを実行します。

### 既存研究との連携

RPVのREADMEで確認したAPIは ProcessingVariableAnalyzer().analyze(...).to_dict()。
今版は独立実行可能なため、そのライブラリをインポートしません。
将来はRPVのD/G/R/S/C/P/L/K/Tを観測特徴として取り込み、候補生成や
評価枠の設定に利用できます。ただし、テキスト類似度由来の数値と
因果状態変数は異なる意味を持つため、直接同一視しないでください。
HohoEngine、TruthSayingEngine、SNR、ODCも同様に観測層として接続予定です。

### 研究の次段階

1. 40段階の指示を事前状態・選択介入・期待結果・実際の生成結果に人手で符号化。
2. 未見の指示を評価用に分離し、候補と実際の選択の一致度・順位を評価。
3. 上記の暫定重みを学習データだけで調整し、単純なランダム選択や固定優先度と比較。
4. 複数主体の目標・信念・隠れ情報、分岐探索と予測誤差更新を導入。
5. 新しい場面や別領域に一般化するか測定。

40段階全体の自然言語抽出や本人の選択予測は未実装です。

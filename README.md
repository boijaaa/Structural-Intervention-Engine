# Structural Intervention Engine (SIE) v0.1.0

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

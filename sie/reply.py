"""相手(LLMなど)の返事を受け取る口。標準ライブラリのみ。

    python -m sie.cyclic examples/operator_and_mark.json --beat 30 --reply

SIEが手を1つ選ぶたびに止まって、相手に投げた結果を聞く。答えた変化が、SIEの予測の
代わりに次の手の出発点になる。文章から変化を読み取ることはしない。読むのは人。

    b.lack+2 b.expectation-1        動いた変数と向きと大きさ
    b.lack+2 # 拾った言葉           # の後ろは、次の手のときにもう一度見せる
    0                               何も動かなかった
    Enter                           返事なし(SIEの予測のまま進む)
    q                               終了

返事は replies.jsonl に1件ずつ残り、同じ条件で動かすと続きから再開する。
"""
import json
import re
from dataclasses import replace

from .core import HOLE, check, unit

EPS = 1e-9
NOTICE = .05   # これより小さい予測は、外れても数えない(0〜10の目盛りで0.5)
TOKEN = re.compile(r'(.+?)[:=]?([+-](?:\d+(?:\.\d*)?|\.\d+))')
WIDE = str.maketrans('＋－−：＝＃．　０１２３４５６７８９', '+--:=#. 0123456789')


class OtherRun(ValueError):
    """記録が、いまの条件で取った返事ではない。"""


def parse(line, scale=None):
    """入力1行 → None / 'q' / {'actual': 変化(0〜1の幅), 'words': 拾った言葉}"""
    head, mark, words = line.partition('#') if '#' in line else line.partition('＃')
    head, words = head.translate(WIDE).strip(), words.strip()
    if head == 'q':
        return 'q'
    if not head:
        if mark:
            raise ValueError('言葉だけでは進めません。動いた変数か、0(動かなかった)を # の前に')
        return None
    actual = {}
    if head != '0':
        for token in head.replace(',', ' ').replace('、', ' ').split():
            m = TOKEN.fullmatch(token)
            if not m:
                raise ValueError(f'読めません: {token}(例: x+1)')
            if m[1] in actual:
                raise ValueError(f'2回出ています: {m[1]}')
            actual[m[1]] = float(m[2]) / (scale or {}).get(m[1], 1)
    reply = {'actual': actual}
    if words:
        reply['words'] = words
    return reply


def check_reply(reply, values, locked=()):
    for k, d in reply['actual'].items():
        if k not in values:
            raise ValueError(f'知らない変数: {k}(使えるのは {" ".join(sorted(values))})')
        if k in locked:
            raise ValueError(f'固定された変数: {k}')
        check(d, -1, 1)


def open_holes(state):
    """言わずに空けてある変数。"""
    return sorted(k for k, u in state.uncertainty.items() if u >= HOLE)


def settle(before, predicted, reply, locked=()):
    """返事を反映した状態と、予測との食い違いを返す。

    値は、返事に書かれた変数だけが動く。辺・枠・不確かさは打った手そのものなので、
    予測どおりに変わる。穴(言わずに空けた変数)には予測がないので、外れには数えず、
    返事に出てきたら埋まったとみなして閉じる。"""
    if reply is None:
        return predicted, dict(reply=None)
    check_reply(reply, before.values, locked)
    values = dict(before.values)
    for k, d in reply['actual'].items():
        values[k] = unit(values[k] + d)

    holes = open_holes(predicted)
    filled = {k: reply['actual'][k] for k in holes if k in reply['actual']}
    uncertainty = {k: 0. if k in filled else u for k, u in predicted.uncertainty.items()}

    def signs(after, least):
        return {k: 1 if after[k] > v else -1 for k, v in before.values.items()
                if k not in holes and abs(after[k] - v) >= least}
    want, got = signs(predicted.values, NOTICE - EPS), signs(values, EPS)
    return replace(predicted, values=values, uncertainty=uncertainty), dict(
        reply=reply, predicted=predicted.values,
        missed=sorted(k for k in want if got.get(k) != want[k]),   # 予測どおりに動かなかった
        extra=sorted(k for k in got if k not in want),             # 予測になかった動き
        filled=filled)                                             # 相手が自分で埋めた穴


def read_records(path):
    """1行に1件のJSON。手で直して改行が消えた記録も読む。"""
    if not path.exists():
        return []
    text, pos, out = path.read_text(encoding='utf-8-sig').strip(), 0, []
    decoder = json.JSONDecoder()
    while pos < len(text):
        item, pos = decoder.raw_decode(text, pos)
        out.append(item)
        while pos < len(text) and text[pos].isspace():
            pos += 1
    return out


class Asker:
    """run(reply=...) に渡す。先に記録済みの返事を使い、尽きたら人に聞いて記録する。"""

    def __init__(self, path, scale=None, locked=(), read=input, show=print,
                 carry=True, unit='手目'):
        self.path, self.scale, self.locked = path, scale or {}, frozenset(locked)
        self.read, self.show = read, show
        # carry=False: 前の返事の言葉を見せない(互いに独立な版を比べるとき)
        self.carry, self.unit = carry, unit
        self.saved, self.step, self.words = read_records(path), 0, None

    def __call__(self, row):
        """row: action, before, predicted, holes, flip → None / 'q' / 返事"""
        self.step += 1
        if self.step <= len(self.saved):
            old = self.saved[self.step - 1]
            if old['action'] != row['action'] or old['before'] != row['before']:
                raise OtherRun(f'{self.path} の{self.step}件目は、別の条件で取った返事です。'
                               '--reply-log で新しい名前を指定してください')
            reply = old['reply']
        else:
            reply = self.ask(row)
            if reply == 'q':
                return 'q'
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open('a', encoding='utf-8') as f:
                print(json.dumps(dict(action=row['action'], before=row['before'], reply=reply),
                                 ensure_ascii=False), file=f)
        if reply and reply.get('words'):
            self.words = reply['words']
        return reply

    def ask(self, row):
        self.show(f"\n{self.step}{self.unit}: {row['action']}")
        holes = row.get('holes', [])
        change = {k: row['predicted'][k] - v for k, v in row['before'].items() if k not in holes}
        big = [f'{k}{d * self.scale.get(k, 1):+.2g}' for k, d in change.items() if abs(d) >= NOTICE - EPS]
        small = sum(EPS < abs(d) < NOTICE - EPS for d in change.values())
        self.show('SIEの予測:', ' '.join(big) or '目立つ変化なし', f'(ほか小さな動き{small}個)' if small else '')
        if row.get('flip'):
            self.show('急に逆を向く手です。理由は言わず、見せる態度だけひっくり返す')
        if holes:
            self.show('空けてある所:', ' '.join(holes), '(相手には言わない。埋めてきたら書く。動きがなければ 名前+0)')
        if self.words and self.carry:
            self.show(f'前に拾った言葉: 「{self.words}」')
        while True:
            try:
                reply = parse(self.read('相手の返事で動いたもの(0=動かず / Enter=予測のまま / q=終了) > '),
                              self.scale)
                if isinstance(reply, dict):
                    check_reply(reply, row['before'], self.locked)
                return reply
            except (EOFError, KeyboardInterrupt):
                self.show()
                return 'q'
            except ValueError as error:
                self.show(error)

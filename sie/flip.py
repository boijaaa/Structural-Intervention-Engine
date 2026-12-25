"""手のひら返し:溜めた分だけ、急に逆を向く。標準ライブラリのみ。

    python -m sie.cyclic examples/operator_and_mark.json --beat 30 --flip b.expectation

  溜める    始めてから(または前に返してから)、その変数がどれだけ動いたかを覚えておく
  返す      溜まった分をまるごと逆へ動かす手を、候補に足す。高く溜めたほど点が高い
  空にする  一度返したら、そこから溜め直し。続けては返せない

返せるのは、相手から見える側だけ。pairs の「実際」の側(本心など)は指定できない。
表の態度がひっくり返るだけで、中身は変わらないから。
"""
from .core import Action

LEAST = .2     # これだけ溜まるまで返せない(0〜10の目盛りで2)
WEIGHT = .5    # 溜まった分に掛けて点に足す(暫定値)
NAME = '手のひら返し'
EPS = 1e-9


class FlipError(ValueError):
    """手のひら返しにできない変数。"""


class Flip:
    def __init__(self, engine, names=(), pairs=()):
        model, values = engine.model, engine.state.values
        inner = {p['truth'] for p in pairs}
        for k in names:
            if k not in values:
                raise FlipError(f'知らない変数は返せません: {k}')
            if k in model.locked:
                raise FlipError(f'固定された変数は返せません: {k}')
            if k in inner:
                raise FlipError(f'返せるのは相手から見える側だけです(中身の側): {k}')
            if model.manipulable and k not in model.manipulable:
                raise FlipError(f'直接は動かせない変数です: {k}')
        self.start = {k: values[k] for k in names}

    def __bool__(self):
        return bool(self.start)

    def stored(self, values):
        """変数ごとの、溜まった分(向きつき)。"""
        return {k: values[k] - v for k, v in self.start.items()}

    def moves(self, values):
        return [Action(f'{NAME} {k}', {k: -d}, cost=abs(d) * .2, flip=k)
                for k, d in self.stored(values).items() if abs(d) >= LEAST - EPS]

    def bonus(self, action):
        return WEIGHT * abs(action.deltas[action.flip]) if action.flip else 0.

    def done(self, action, values):
        """返した後は、いまの値から溜め直す。"""
        if action.flip:
            self.start[action.flip] = values[action.flip]

"""Lunation Engine: 気分の極を月の満ち欠けで動かす。標準ライブラリのみ。

    python -m sie.lunation examples/operator_and_mark.json --beat 30

世界の層(シミュレーター、新規性、閉じる手を外す、止まり方)は sie.cyclic と同じで、
極の重み P の動かし方だけが違う。1手を2日と数え、1周はだいたい28日。

  新月 new     溜まった重みを流して平らに近づける。前の主役は弱めて始める
  上弦 waxing  いくつもの極が育ち、差が開いていく(点の高い極が少し有利)
  満月 full    いちばん育った極が1つ、主役に決まる
  下弦 waning  主役が居座る。山なりに強まり、最後は落ちて次の新月へ

本物の月と違い、1周の長さは毎回ゆらぐ(21〜35日)。ゆらぐのは上弦で、下弦は14日のまま。
世界が閉じはじめたとき(inject)は、予定を待たずに新月へ戻る。

手で書いたグラフを探るための仕組みで、人の気分を測ったり予測したりしない。
"""
import math

from . import cyclic

DEFAULTS = dict(days_per_step=2., mean=28., sd=2.5, shortest=21., longest=35.,
                new=5., full=2., waning=14.,
                flush=.6, fade=.3, growth=.18, taste=.10, jitter=.10,
                low=.35, high=.70)
EPS = 1e-12


class Lunation:
    def __init__(self, groups, rng, **params):
        unknown = set(params) - set(DEFAULTS)
        if unknown:
            raise ValueError(f'unknown parameter: {sorted(unknown)}')
        self.c = dict(DEFAULTS, **params)
        self.groups, self.K, self.rng = list(groups), len(groups), rng
        if not self.K:
            raise ValueError('at least one pole is required')
        self.P = [1. / self.K] * self.K
        self.lead, self.cycle = None, 0
        self.length = self._draw_length()
        # どこから始まるかもくじで決める
        self.day = rng.random() * self.length

    def _draw_length(self):
        c = self.c
        return min(c['longest'], max(c['shortest'], self.rng.gauss(c['mean'], c['sd'])))

    def phase(self):
        c, d = self.c, self.day
        wane = self.length - c['waning']
        if d < c['new']:
            return 'new'
        if d < wane - c['full']:
            return 'waxing'
        return 'full' if d < wane else 'waning'

    def ring(self):
        return sorted(range(self.K), key=lambda k: (-self.P[k], k))

    def _norm(self, P):
        P = [max(p, EPS) for p in P]
        s = sum(P)
        return [p / s for p in P]

    def _begin(self):
        self.day, self.cycle, self.length = 0., self.cycle + 1, self._draw_length()
        if self.lead is not None:
            self.P[self.lead] *= self.c['fade']
        self.P, self.lead = self._norm(self.P), None

    def suppress(self, k):
        excess = max(0., self.P[k] - 1. / self.K)
        cut = .18 * excess
        if cut <= 0 or self.K < 2:
            return 0.
        self.P[k] -= cut
        for j in range(self.K):
            if j != k:
                self.P[j] += cut / (self.K - 1)
        self.P = self._norm(self.P)
        return cut

    def _pull(self, weight):
        rest = 1. - self.P[self.lead]
        self.P = [weight if k == self.lead else (1. - weight) * p / max(rest, EPS)
                  for k, p in enumerate(self.P)]

    def step(self, allowed, bias, inject=False):
        c, K = self.c, self.K
        if inject:
            self._begin()
        ph = self.phase()
        if K > 1:
            if ph == 'new':
                self.P = [(1 - c['flush']) * p + c['flush'] / K for p in self.P]
            elif ph == 'waxing':
                known = [b for b in bias if b is not None]
                mid = sum(known) / len(known) if known else 0.
                self.P = self._norm([
                    p ** (1 + c['growth'])
                    * math.exp(c['taste'] * ((b if b is not None else mid) - mid)
                               + self.rng.gauss(0, c['jitter']))
                    for p, b in zip(self.P, bias)])
            else:
                if self.lead is None:
                    self.lead = max(allowed, key=lambda k: self.P[k])
                x = 0. if ph == 'full' else 1 - (self.length - self.day) / c['waning']
                self._pull(c['low'] + (c['high'] - c['low']) * math.sin(math.pi * min(1., max(0., x))))
            self.P = self._norm(self.P)
        weights = [self.P[k] for k in allowed]
        r, s = self.rng.random() * sum(weights), allowed[-1]
        for k, w in zip(allowed, weights):
            r -= w
            if r <= 0:
                s = k
                break
        info = dict(P=[round(p, 6) for p in self.P], phase=ph, day=round(self.day, 1),
                    cycle=self.cycle, lead=self.lead, ring=self.ring(), mode=ph,
                    gamma=0., immune=[], warning=inject)
        self.day += c['days_per_step']
        if self.day >= self.length:
            self._begin()
        return s, info


def run(data, poles=None, agents=None, **settings):
    """sie.cyclic.run with the moon in place of the rotating ring."""
    return cyclic.run(data, poles, agents, selector=Lunation, **settings)


def main():
    cyclic.main(Lunation, 'Lunation Engine over SIE', 'lunation_trace.json')


if __name__ == '__main__':
    main()

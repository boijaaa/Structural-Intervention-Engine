"""Cyclic Priority Dynamics over SIE. Standard library only.

Two layers.

Selection layer: a distribution P over poles (moods). Poles are extracted
automatically: change patterns are linked when their Jaccard overlap reaches
tau, and every connected component of one agent is one pole. P is updated
with the Controlled Reinforced Selection Dynamics rules, in the order of the
Rotating Sushi Dynamics reference implementation:

    rotation force -> sample and reinforce -> persistence and target bias
    -> ring diffusion (ring = poles sorted by P, rebuilt every step)
    -> group synchronisation (poles of one agent align, agents stay apart)
    -> rotation -> hysteresis mode -> adaptive anti-convergence
    -> immune suppression -> critical injection -> noise

World layer: the unchanged SIE simulator, structural novelty, guard and
learned taste. Inside the drawn pole the best structurally new move is
executed.

Closing ("yamenasai"): pairs of belief and truth variables measure how far
apart they are. A move that would shrink the mean gap by more than eps_c is
cut before it happens. A slower closing over the last few steps triggers a
critical injection into P. When moves were cut, the executed pole is recorded
as the way of stopping; a pole that does most of the stopping is suppressed.

Stopping: when no pole has a structurally new move left.

These are toy dynamics for exploring a hand-built graph. They do not measure
or predict a person.
"""
import argparse
import json
import math
import random
from pathlib import Path

from .cli import load_case
from .core import HoleError, distance
from .flip import Flip, FlipError
from .reply import Asker, OtherRun, open_holes, settle
from .sesm import Guard, Learner, changes_between, novelty, pattern

DEFAULTS = dict(
    alpha=.015,            # reinforcement of the drawn pole (01)
    beta_persist=.015,     # larger poles grow a little (04-08)
    beta_target=.03,       # pull towards the pole the world favours (02, 03)
    rotation=.035,         # rotation amplitude A (09)
    omega=.08, omega_jitter=.015,
    diffusion=.04,         # ring diffusion between neighbours (09)
    gamma=.08,             # anti-convergence towards 1/K (04, 09)
    gamma_slope=.25, dominance=.55,
    immune=.50, immune_strength=.18,
    noise=.005,
    k_in=.05, k_out=.01,   # group synchronisation (05, 06)
    d_lower=.35, d_upper=.60,          # hysteresis (07, 08)
    eta=.12,               # critical injection strength (08)
    h_min=.72,             # entropy floor as a share of log K (08)
)
EPS = 1e-12


def agent_of(name, agents=None):
    if agents and name in agents:
        return agents[name]
    return name.split('.', 1)[0] if '.' in name else 'all'


def change_parts(parts):
    return frozenset(p for p in parts if p[0] == 'change')


def by_agent(parts, agents=None):
    out = {}
    for p in parts:
        out.setdefault(agent_of(p[1], agents), set()).add(p)
    return {a: frozenset(s) for a, s in out.items()}


def jaccard(a, b):
    return len(a & b) / len(a | b) if a | b else 0.


def pole_name(parts):
    marks = {'+': '↑', '-': '↓'}
    return ' '.join(f'{v}{marks[s]}' for _, v, s in sorted(parts, key=lambda p: (p[1], p[2])))


def extract_poles(samples, agents=None, tau=.5):
    """samples: (label, change parts). One pole per connected component of
    one agent; poles come largest first, which is their data rank."""
    if not 0 < tau <= 1:
        raise ValueError('tau must be in (0, 1]')
    groups = {}
    for label, parts in samples:
        for a, sub in by_agent(parts, agents).items():
            groups.setdefault(a, []).append((label, sub))
    poles = []
    for a in sorted(groups):
        items = groups[a]
        parent = list(range(len(items)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                if jaccard(items[i][1], items[j][1]) >= tau:
                    parent[find(i)] = find(j)
        comps = {}
        for i in range(len(items)):
            comps.setdefault(find(i), []).append(items[i])
        for members in comps.values():
            core = frozenset().union(*(m[1] for m in members))
            poles.append(dict(agent=a, labels=[m[0] for m in members],
                              patterns=[m[1] for m in members], parts=core))
    poles.sort(key=lambda p: (-len(p['labels']), p['agent'], pole_name(p['parts'])))
    for p in poles:
        p['name'] = pole_name(p['parts'])
    return poles


def assign(parts, poles, agents=None):
    """Pole whose members overlap the move's changes most; None if no overlap."""
    subs = by_agent(change_parts(parts), agents)
    best, where = 0., None
    for k, pole in enumerate(poles):
        sub = subs.get(pole['agent'])
        if not sub:
            continue
        score = max(jaccard(sub, m) for m in pole['patterns'])
        if score > best:
            best, where = score, k
    return where


def entropy(P):
    return -sum(p * math.log(max(p, EPS)) for p in P)


def sanitize(P):
    P = [max(p, EPS) for p in P]
    s = sum(P)
    return [p / s for p in P]


class Selector:
    """Controlled Reinforced Selection Dynamics over K poles."""

    def __init__(self, groups, rng, **params):
        unknown = set(params) - set(DEFAULTS)
        if unknown:
            raise ValueError(f'unknown parameter: {sorted(unknown)}')
        self.c = dict(DEFAULTS, **params)
        self.groups = list(groups)
        self.K = len(self.groups)
        if not self.K:
            raise ValueError('at least one pole is required')
        self.rng = rng
        self.P = [1. / self.K] * self.K
        self.theta = [2 * math.pi * k / self.K for k in range(self.K)]
        self.omega = [self.c['omega'] + rng.uniform(-self.c['omega_jitter'], self.c['omega_jitter'])
                      for _ in range(self.K)]
        self.mode = 'converge'
        self.prev = (max(self.P), entropy(self.P))

    def ring(self):
        """Poles sorted by P, largest first; the last one closes the ring.
        Ties keep the data rank."""
        return sorted(range(self.K), key=lambda k: (-self.P[k], k))

    def diffuse(self, P):
        order = self.ring()
        out = P[:]
        for pos, k in enumerate(order):
            left, right = order[pos - 1], order[(pos + 1) % self.K]
            out[k] += self.c['diffusion'] * ((P[left] + P[right]) / 2 - P[k])
        return out

    def synchronise(self, P):
        if len(set(self.groups)) < 2:
            return P
        avg = {}
        for g in set(self.groups):
            ks = [k for k in range(self.K) if self.groups[k] == g]
            avg[g] = sum(P[k] for k in ks) / len(ks)
        out = P[:]
        for k, g in enumerate(self.groups):
            others = [v for h, v in avg.items() if h != g]
            out[k] += self.c['k_in'] * (avg[g] - P[k]) + self.c['k_out'] * (sum(others) / len(others) - P[k])
        return out

    def suppress(self, k):
        """Immune response aimed at one pole, e.g. a habitual way of stopping."""
        excess = max(0., self.P[k] - 1. / self.K)
        cut = self.c['immune_strength'] * excess
        if cut <= 0 or self.K < 2:
            return 0.
        self.P[k] -= cut
        for j in range(self.K):
            if j != k:
                self.P[j] += cut / (self.K - 1)
        self.P = sanitize(self.P)
        return cut

    def step(self, allowed, bias, inject=False):
        """Draw a pole among the allowed ones, then update P."""
        c, K = self.c, self.K
        info = dict(warning=False, immune=[], ring=None)
        if K == 1:
            return 0, dict(info, P=[1.], mode=self.mode, gamma=0., ring=[0])
        # 1. rotation force, zero-sum
        rot = []
        for k in range(K):
            self.theta[k] += self.omega[k]
            rot.append(c['rotation'] * math.sin(self.theta[k]))
        mean_rot = sum(rot) / K
        rot = [r - mean_rot for r in rot]
        # 2. draw among the allowed poles and reinforce the drawn one
        weights = [self.P[k] for k in allowed]
        r, s = self.rng.random() * sum(weights), allowed[-1]
        for k, w in zip(allowed, weights):
            r -= w
            if r <= 0:
                s = k
                break
        P = [p + c['alpha'] if k == s else p - c['alpha'] / (K - 1) for k, p in enumerate(self.P)]
        # 3. persistence and target bias; mode scales beta
        mb = 1.5 if self.mode == 'converge' else .5
        known = [b for b in bias if b is not None]
        centre = sum(known) / len(known) if known else 0.
        for k in range(K):
            P[k] += mb * c['beta_persist'] * P[k]
            if bias[k] is not None:
                P[k] += mb * c['beta_target'] * (bias[k] - centre)
        P = sanitize(P)
        # 4. ring diffusion on the ring sorted by the current P
        self.P = P
        info['ring'] = self.ring()
        P = sanitize(self.diffuse(P))
        # 5. group synchronisation
        P = sanitize(self.synchronise(P))
        # 6. rotation
        P = sanitize([p + r for p, r in zip(P, rot)])
        # 7. hysteresis mode
        D = max(P)
        if D > c['d_upper']:
            self.mode = 'diffuse'
        elif D < c['d_lower']:
            self.mode = 'converge'
        mg, mn = (.5, .5) if self.mode == 'converge' else (1.5, 1.5)
        # 8. adaptive anti-convergence
        gamma = mg * c['gamma'] + (c['gamma_slope'] * (D - c['dominance']) if D > c['dominance'] else 0.)
        P = sanitize([p - gamma * (p - 1. / K) for p in P])
        # 9. immune suppression
        mass, hit = 0., []
        for k in range(K):
            if P[k] > c['immune']:
                cut = c['immune_strength'] * (P[k] - c['immune'])
                P[k] -= cut
                mass += cut
                hit.append(k)
        if mass:
            receivers = [k for k in range(K) if k not in hit] or list(range(K))
            for k in receivers:
                P[k] += mass / len(receivers)
        P = sanitize(P)
        info['immune'] = hit
        # 10. critical injection: a closing world, or the entropy floor.
        # The rotation itself moves D and H by more than eps_d / eps_h every
        # few steps, so those rates are recorded but do not trigger here.
        D, H = max(P), entropy(P)
        info['rates'] = (round(D - self.prev[0], 6), round(H - self.prev[1], 6))
        if inject or H < c['h_min'] * math.log(K):
            P = [(1 - c['eta']) * p + c['eta'] / K for p in P]
            info['warning'] = True
        # 11. noise
        P = sanitize([p + (self.rng.random() - .5) * mn * c['noise'] for p in P])
        self.P = P
        self.prev = (max(P), entropy(P))
        return s, dict(info, P=[round(p, 6) for p in P], mode=self.mode, gamma=round(gamma, 6))


def closure(values, pairs):
    """Mean |belief - truth|. None without pairs."""
    if not pairs:
        return None
    return sum(abs(values[p['belief']] - values[p['truth']]) for p in pairs) / len(pairs)


def poles_from_beats(beats_data, tau=.5):
    samples = []
    for b in beats_data['beats']:
        parts = frozenset(('change', k, '+' if d > 0 else '-')
                          for k, d in b.get('actual', {}).items() if d)
        if parts:
            samples.append((b['id'], parts))
    agents = {k: v.get('agent', agent_of(k)) for k, v in beats_data['variables'].items()}
    return extract_poles(samples, agents, tau), agents


def run(data, poles=None, agents=None, pairs=None, budget=12, seed=0, tau=.5,
        eps_c=.05, window=3, stop_share=.5, learner=None, params=None,
        selector=Selector, reply=None):
    if budget < 0 or not 0 < stop_share <= 1 or window < 1:
        raise ValueError('invalid settings')
    learner = learner or Learner()
    engine, actions = load_case(data)
    guard = Guard(data.get('guard'))
    pairs = data.get('pairs', []) if pairs is None else pairs
    holes = data.get('holes', [])
    engine.check_holes(holes)
    names = set(engine.state.values)
    if any({p['belief'], p['truth']} - names for p in pairs):
        raise ValueError('unknown pair variable')
    flip = Flip(engine, data.get('flips', []), pairs)
    if poles is None:
        ranked, _ = engine.rank(actions + engine.candidates())
        poles = extract_poles([(e.action.name, change_parts(pattern(engine.state, e))) for e in ranked],
                              agents, tau)
    meta = [dict(name=p['name'], agent=p['agent'], size=len(p['labels']), members=p['labels'])
            for p in poles]
    if not poles:
        return dict(stop_reason='no_feasible_candidate', steps=0, poles=meta, trace=[])
    rng = random.Random(seed)
    sel = selector([p['agent'] for p in poles], rng, **(params or {}))
    K = len(poles)
    memory, trace, stops, gaps = [], [], [0] * K, []
    inject, reason = False, 'budget_exhausted'
    for _ in range(budget):
        moves, held = engine.with_holes(actions + engine.candidates() + flip.moves(engine.state.values), holes)
        ranked, rejected = engine.rank(moves)
        rejected += held
        if not ranked:
            reason = 'no_feasible_candidate'
            break
        c_now = closure(engine.state.values, pairs)
        per, cut, outside = [[] for _ in range(K)], [], []
        for e in ranked:
            parts = pattern(engine.state, e)
            k = assign(parts, poles, agents)
            if k is None:
                outside.append(e.action.name)
                continue
            n = novelty(parts, memory)
            fear = guard.penalty(e.action)
            base = e.score + .4 * n - .25 * (1 - n) - fear + flip.bonus(e.action)
            x = dict(e.metrics, structural=n)
            ops = [op for op in ('connect', 'disconnect', 'deltas', 'reframe', 'observe', 'blank')
                   if getattr(e.action, op)]
            x['op:' + '+'.join(ops)] = 1.
            taste = max(-.3, min(.3, learner.predict(0., x)))
            dc = closure(e.prediction.state.values, pairs) - c_now if c_now is not None else 0.
            row = dict(e=e, parts=parts, n=n, score=base + n * taste, base=base, fear=fear, dc=dc, x=x)
            if dc < -eps_c:
                cut.append((k, e.action.name, round(dc, 4)))
            else:
                per[k].append(row)
        fresh = [[r for r in rows if r['n'] > 0] for rows in per]
        allowed = [k for k in range(K) if fresh[k]]
        if not allowed:
            reason = 'exploration_saturated'
            trace.append(dict(executed=False, cut=cut, outside=outside, P=[round(p, 6) for p in sel.P]))
            break
        bias = [max(r['score'] for r in fresh[k]) if fresh[k] else None for k in range(K)]
        k, info = sel.step(allowed, bias, inject)
        inject = False
        best = max(fresh[k], key=lambda r: (r['score'], r['e'].action.name))
        e = best['e']
        old = engine.state
        after, answered = e.prediction.state, {}
        if reply:
            answer = reply(dict(action=e.action.name, before=old.values, predicted=after.values,
                                holes=open_holes(after), flip=e.action.flip))
            if answer == 'q':
                reason = 'user_stop'
                break
            after, answered = settle(old, after, answer, engine.model.locked)
        suppressed = 0.
        if cut:
            stops[k] += 1
            if sum(stops) >= 2 and stops[k] / sum(stops) > stop_share:
                suppressed = sel.suppress(k)
        engine.state = after
        engine.history.append(engine.state)
        engine.counts[engine.signature(e.action)] += 1
        memory.append(best['parts'])
        happened = best['parts']
        if answered.get('reply'):
            # Remember the tried change and the one that came back.
            happened = changes_between(old, engine.state)
            memory.append(happened)
        c_after = closure(engine.state.values, pairs)
        if c_after is not None:
            gaps.append(c_after)
            if len(gaps) > window and gaps[-1] - gaps[-1 - window] < -eps_c:
                inject = True
        trace.append(dict(executed=True, pole=poles[k]['name'], pole_index=k, action=e.action.name,
                          structural=round(best['n'], 4), score=round(best['score'], 4),
                          fear=best['fear'], closure_change=round(best['dc'], 4),
                          closure=None if c_after is None else round(c_after, 4),
                          cut=cut, outside=outside, stop_counts=stops[:],
                          stop_suppressed=round(suppressed, 6), next_injection=inject,
                          before=old.values, after=engine.state.values,
                          movement=distance(old, engine.state), pattern=sorted(happened),
                          rejected=rejected, **answered, **info))
        if holes:
            trace[-1]['open_holes'] = open_holes(engine.state)
        if flip:
            flip.done(e.action, engine.state.values)
            trace[-1].update(flip=e.action.flip or None, stored=flip.stored(engine.state.values))
    return dict(stop_reason=reason, steps=sum(t['executed'] for t in trace), poles=meta,
                seed=seed, trace=trace)


def main(selector=Selector, description='Cyclic Priority Dynamics over SIE',
         output='cyclic_trace.json'):
    p = argparse.ArgumentParser(description=description)
    p.add_argument('case', type=Path, help='SIE case JSON, or a sie-beats dataset with --beat')
    p.add_argument('--beat', help='with a sie-beats dataset: start just before this beat')
    p.add_argument('--budget', type=int, default=12)
    p.add_argument('--seed', type=int, default=0)
    p.add_argument('--tau', type=float, default=.5)
    p.add_argument('--eps-c', type=float, default=.05)
    p.add_argument('--reply', action='store_true', help='ask what the partner actually changed after every move')
    p.add_argument('--reply-log', type=Path, default=Path('replies.jsonl'))
    p.add_argument('--blank', nargs='+', metavar='VAR', help='variables a move may leave unsaid (adds to "holes" in the case)')
    p.add_argument('--flip', nargs='+', metavar='VAR', help='variables that may suddenly be turned around once enough has built up (adds to "flips")')
    p.add_argument('--output', type=Path, default=Path(output))
    a = p.parse_args()
    if a.output.resolve() == a.case.resolve():
        p.error('case and output must be different files')
    if a.reply and a.reply_log.resolve() in {a.case.resolve(), a.output.resolve()}:
        p.error('--reply-log must differ from the other files')
    data = json.loads(a.case.read_text(encoding='utf-8-sig'))
    poles = agents = scale = None
    if data.get('format', '').startswith('sie-beats'):
        if not a.beat:
            p.error('a sie-beats dataset needs --beat')
        from .beats import to_case
        poles, agents = poles_from_beats(data, a.tau)
        case = to_case(data, a.beat)
        scale = {k: v.get('max', 10) for k, v in data['variables'].items()}
        case['pairs'] = [dict(belief=q['belief'], truth=q['truth']) for q in data.get('pairs', [])]
        if any(scale[q['belief']] != scale[q['truth']] for q in data.get('pairs', [])):
            p.error('pair variables must share a scale')
        data = case
    if a.blank:
        data['holes'] = list(dict.fromkeys(data.get('holes', []) + a.blank))
    if a.flip:
        data['flips'] = list(dict.fromkeys(data.get('flips', []) + a.flip))
    asker = Asker(a.reply_log, scale, data.get('model', {}).get('locked', [])) if a.reply else None
    try:
        result = run(data, poles, agents, budget=a.budget, seed=a.seed, tau=a.tau, eps_c=a.eps_c,
                     selector=selector, reply=asker)
    except (OtherRun, HoleError, FlipError) as error:
        p.error(str(error))
    print('極', ' / '.join(f"{m['agent']}:{m['name']}({m['size']})" for m in result['poles']))
    for t in result['trace']:
        if t['executed']:
            print('実行', t['action'], '極', t['pole'], '新規性', t['structural'],
                  'P最大', max(t['P']), t['mode'], '切った', len(t['cut']),
                  '注入' if t['warning'] else '',
                  *(['埋まった', *t['filled']] if t.get('filled') else []))
        else:
            print('保留', '切った', len(t['cut']))
    print(result['stop_reason'], 'seed', a.seed)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()

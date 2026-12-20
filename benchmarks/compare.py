"""Compare SIE's selection with simple baselines. Standard library only.

    python -m benchmarks.compare examples/explore.json examples/domain_transfer.json examples/feedback.json

Metric: how many distinct structural patterns (sie.sesm.pattern) each strategy
discovers, and how many executed steps repeated a pattern already seen.

Two settings, so that stopping early is not counted as finding less:
  own stop  each strategy uses its own stopping rule
            (sie.sesm: threshold 0.15 / patience 2, sie.cli: threshold 0.001).
            The baselines have no stopping rule and use the whole budget.
  no stop   every strategy uses the whole budget.

Random is averaged over seeds. This measures exploration coverage only,
not whether the choices match a person's choices.
"""
import argparse
import json
import random
from pathlib import Path
from statistics import mean
from sie.cli import load_case
from sie.sesm import pattern, run

CLI_THRESHOLD = .001   # default of sie.cli / Explorer.run
SESM_THRESHOLD = .15   # default of sie.sesm


def play(data, choose, budget, threshold=None):
    """Run the v0.1 simulator, choosing with `choose`.
    With a threshold, stop like sie.cli does (best score below threshold)."""
    engine, actions = load_case(data)
    seen, steps, wasted = set(), 0, 0
    for _ in range(budget):
        ranked, _ = engine.rank(actions + engine.candidates())
        if not ranked or (threshold is not None and ranked[0].score < threshold):
            break
        e = choose(engine, ranked)
        parts = frozenset(pattern(engine.state, e))
        wasted += parts in seen
        seen.add(parts)
        engine.state = e.prediction.state
        engine.history.append(engine.state)
        engine.counts[engine.signature(e.action)] += 1
        steps += 1
    return steps, len(seen), wasted


def sesm(data, budget, threshold):
    r = run(data, budget=budget, threshold=threshold)
    pats = [frozenset(map(tuple, t['pattern'])) for t in r['trace'] if t['executed']]
    return len(pats), len(set(pats)), len(pats) - len(set(pats))


def top(engine, ranked):
    return ranked[0]                                   # v0.1 fixed score


def by_name(engine, ranked):
    return min(ranked, key=lambda e: e.action.name)    # fixed priority


def max_propagation(engine, ranked):
    return max(ranked, key=lambda e: e.metrics['propagation'])


def main():
    p = argparse.ArgumentParser()
    p.add_argument('cases', nargs='+', type=Path)
    p.add_argument('--budget', type=int, default=8)
    p.add_argument('--seeds', type=int, default=50)
    a = p.parse_args()
    print('| case | setting | strategy | steps | distinct patterns | wasted steps |')
    print('|---|---|---|---|---|---|')
    for path in a.cases:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        b = a.budget
        rows = [
            ('own stop', 'sie.sesm (novelty)', sesm(data, b, SESM_THRESHOLD)),
            ('own stop', 'sie.cli (fixed score)', play(data, top, b, CLI_THRESHOLD)),
            ('no stop', 'sie.sesm (novelty)', sesm(data, b, -1.)),
            ('no stop', 'sie.cli (fixed score)', play(data, top, b)),
            ('no stop', 'fixed priority', play(data, by_name, b)),
            ('no stop', 'max propagation', play(data, max_propagation, b)),
        ]
        rnd = [play(data, lambda e, rk, g=random.Random(s): g.choice(rk), b)
               for s in range(a.seeds)]
        rows.append(('no stop', 'random (mean)',
                     tuple(round(mean(x[i] for x in rnd), 2) for i in range(3))))
        for setting, name, (steps, distinct, wasted) in rows:
            print(f'| {path.name} | {setting} | {name} | {steps} | {distinct} | {wasted} |')


if __name__ == '__main__':
    main()

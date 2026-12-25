import json
import random
import unittest
from pathlib import Path

from sie import beats
from sie.cyclic import poles_from_beats
from sie.lunation import Lunation, run

ROOT = Path(__file__).parents[1]


def load(name):
    return json.loads((ROOT / 'examples' / name).read_text(encoding='utf-8'))


def moon(K=5, seed=0, **kw):
    return Lunation(['g'] * K, random.Random(seed), **kw)


class Phases(unittest.TestCase):
    def test_order_of_phases(self):
        m, seen = moon(), []
        for _ in range(400):
            ph = m.step(list(range(5)), [None] * 5)[1]['phase']
            if not seen or seen[-1] != ph:
                seen.append(ph)
        order = ['new', 'waxing', 'full', 'waning']
        i = order.index(seen[0])
        self.assertEqual(seen, [order[(i + n) % 4] for n in range(len(seen))])

    def test_length_varies_within_bounds(self):
        m, lengths = moon(), set()
        for _ in range(2000):
            m.step(list(range(5)), [None] * 5)
            lengths.add(m.length)
        self.assertGreater(len(lengths), 10)
        self.assertTrue(all(21 <= x <= 35 for x in lengths))

    def test_distribution_stays_valid_and_every_pole_leads(self):
        m, leads = moon(), set()
        for _ in range(1000):
            info = m.step(list(range(5)), [None] * 5)[1]
            self.assertAlmostEqual(sum(m.P), 1.0)
            self.assertTrue(all(p > 0 for p in m.P))
            leads.add(info['lead'])
        self.assertEqual(leads - {None}, set(range(5)))

    def test_leader_is_released_at_new_moon(self):
        m = moon(K=4)
        m.lead, m.P = 0, [.7, .1, .1, .1]
        m._begin()
        self.assertIsNone(m.lead)
        self.assertLess(m.P[0], .7)

    def test_closing_world_brings_the_new_moon_early(self):
        m = moon()
        m.day = m.length - 6
        self.assertEqual(m.step(list(range(5)), [None] * 5, inject=True)[1]['phase'], 'new')

    def test_draw_respects_allowed_poles(self):
        m = moon()
        for _ in range(200):
            self.assertIn(m.step([1, 3], [None] * 5)[0], (1, 3))

    def test_single_pole_and_unknown_parameter(self):
        self.assertEqual(moon(K=1).step([0], [None])[0], 0)
        with self.assertRaises(ValueError):
            moon(nope=1)


class World(unittest.TestCase):
    def test_examples_stop_when_novelty_runs_out(self):
        for name in ('explore.json', 'domain_transfer.json', 'feedback.json', 'quiet_watch.json'):
            r = run(load(name))
            self.assertEqual(r['stop_reason'], 'exploration_saturated', name)
            self.assertTrue(all(t['structural'] > 0 for t in r['trace'] if t['executed']), name)

    def test_same_seed_same_run(self):
        data = load('operator_and_mark.json')
        poles, agents = poles_from_beats(data)
        case = beats.to_case(data, '30')
        case['pairs'] = [dict(belief=p['belief'], truth=p['truth']) for p in data['pairs']]
        a, b = (run(case, poles, agents, budget=6, seed=1) for _ in range(2))
        self.assertEqual([t.get('action') for t in a['trace']], [t.get('action') for t in b['trace']])


if __name__ == '__main__':
    unittest.main()

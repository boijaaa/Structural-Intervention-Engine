import json
import random
import unittest
from pathlib import Path

from sie import beats
from sie.cyclic import (Selector, assign, closure, entropy, extract_poles, poles_from_beats, run)

ROOT = Path(__file__).parents[1]


def load(name):
    return json.loads((ROOT / 'examples' / name).read_text(encoding='utf-8'))


def ch(*items):
    return frozenset(('change', v, s) for v, s in items)


class Extraction(unittest.TestCase):
    def test_components_per_agent_largest_first(self):
        poles = extract_poles([
            ('1', ch(('a.x', '+'))),
            ('2', ch(('a.x', '+'), ('a.y', '+'))),
            ('3', ch(('a.z', '-'))),
            ('4', ch(('b.x', '+'))),
        ])
        self.assertEqual([(p['agent'], sorted(p['labels'])) for p in poles],
                         [('a', ['1', '2']), ('a', ['3']), ('b', ['4'])])
        self.assertEqual(poles[0]['name'], 'a.x↑ a.y↑')

    def test_one_change_feeds_each_agent_separately(self):
        poles = extract_poles([('1', ch(('a.x', '+'), ('b.y', '-')))])
        self.assertEqual(sorted(p['agent'] for p in poles), ['a', 'b'])

    def test_assign_picks_largest_overlap(self):
        poles = extract_poles([('1', ch(('a.x', '+'))), ('2', ch(('a.z', '-')))])
        self.assertEqual(poles[assign(ch(('a.z', '-')), poles)]['name'], 'a.z↓')
        self.assertIsNone(assign(ch(('a.q', '+')), poles))

    def test_beats_poles_split_by_character(self):
        poles, agents = poles_from_beats(load('operator_and_mark.json'))
        self.assertEqual({p['agent'] for p in poles}, {'a', 'b'})
        sizes = [len(p['labels']) for p in poles]
        self.assertEqual(sizes, sorted(sizes, reverse=True))


class SelectionLayer(unittest.TestCase):
    def selector(self, K=5, seed=0, **kw):
        return Selector(['g'] * K, random.Random(seed), **kw)

    def test_distribution_stays_valid_and_never_fixes(self):
        s = self.selector(K=5)
        leaders = set()
        for _ in range(400):
            s.step(list(range(5)), [None] * 5)
            self.assertAlmostEqual(sum(s.P), 1.0)
            self.assertTrue(all(p > 0 for p in s.P))
            leaders.add(max(range(5), key=lambda k: s.P[k]))
        self.assertGreater(len(leaders), 1)
        self.assertLess(max(s.P), .9)

    def test_same_seed_same_run(self):
        a, b = self.selector(seed=7), self.selector(seed=7)
        for _ in range(50):
            self.assertEqual(a.step(list(range(5)), [None] * 5)[0], b.step(list(range(5)), [None] * 5)[0])

    def test_ring_is_sorted_by_P_and_closes(self):
        s = self.selector(K=4)
        s.P = [.1, .6, .05, .25]
        self.assertEqual(s.ring(), [1, 3, 0, 2])

    def test_sorted_ring_feeds_the_weakest_from_the_leader(self):
        s = self.selector(K=4)
        P = [.6, .25, .1, .05]
        s.P = P
        out = s.diffuse(P)
        gains = [o - p for o, p in zip(out, P)]
        self.assertEqual(max(range(4), key=lambda k: gains[k]), 3)
        self.assertLess(gains[0], 0)

    def test_draw_respects_allowed_poles(self):
        s = self.selector(K=5)
        for _ in range(100):
            self.assertIn(s.step([1, 3], [None] * 5)[0], (1, 3))

    def test_suppress_moves_mass_away(self):
        s = self.selector(K=3)
        s.P = [.6, .2, .2]
        self.assertGreater(s.suppress(0), 0)
        self.assertLess(s.P[0], .6)

    def test_single_pole(self):
        s = self.selector(K=1)
        self.assertEqual(s.step([0], [None])[0], 0)

    def test_unknown_parameter(self):
        with self.assertRaises(ValueError):
            self.selector(nope=1)


class WorldLayer(unittest.TestCase):
    def test_examples_stop_when_novelty_runs_out(self):
        for name in ('explore.json', 'domain_transfer.json', 'feedback.json', 'quiet_watch.json'):
            r = run(load(name))
            self.assertEqual(r['stop_reason'], 'exploration_saturated', name)
            self.assertTrue(all(t['structural'] > 0 for t in r['trace'] if t['executed']), name)

    def test_closing_move_is_cut_before_it_happens(self):
        case = {
            'state': {'values': {'a.belief': 0.9, 'a.truth': 0.1, 'a.other': 0.5}},
            'model': {'manipulable': ['a.belief', 'a.other']},
            'pairs': [{'belief': 'a.belief', 'truth': 'a.truth'}],
            'actions': [{'name': 'reveal', 'deltas': {'a.belief': -0.6}}],
        }
        r = run(case)
        executed = [t['action'] for t in r['trace'] if t.get('executed')]
        self.assertNotIn('reveal', executed)
        self.assertIn('reveal', [c[1] for t in r['trace'] for c in t['cut']])
        self.assertTrue(executed)

    def test_closure_measure(self):
        self.assertIsNone(closure({'x': 1}, []))
        self.assertAlmostEqual(closure({'x': .9, 'y': .1}, [{'belief': 'x', 'truth': 'y'}]), .8)

    def test_beats_case_runs_and_is_reproducible(self):
        data = load('operator_and_mark.json')
        poles, agents = poles_from_beats(data)
        case = beats.to_case(data, '30')
        case['pairs'] = [dict(belief=p['belief'], truth=p['truth']) for p in data['pairs']]
        a = run(case, poles, agents, budget=6, seed=1)
        b = run(case, poles, agents, budget=6, seed=1)
        self.assertEqual([t.get('action') for t in a['trace']], [t.get('action') for t in b['trace']])
        self.assertGreater(a['steps'], 0)

    def test_unknown_pair_variable(self):
        case = load('explore.json')
        case['pairs'] = [{'belief': 'nope', 'truth': '調査'}]
        with self.assertRaises(ValueError):
            run(case)


if __name__ == '__main__':
    unittest.main()

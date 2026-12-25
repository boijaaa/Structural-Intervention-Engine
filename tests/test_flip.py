import json
import unittest
from pathlib import Path

from sie import beats, cyclic, lunation, sesm
from sie.cli import load_case
from sie.flip import LEAST, NAME, WEIGHT, Flip, FlipError

ROOT = Path(__file__).parents[1]


def load(name):
    return json.loads((ROOT / 'examples' / name).read_text(encoding='utf-8'))


def small(**model):
    return {'state': {'values': {'warmth': .2, 'heart': .5, 'fixed': .5}},
            'model': {'locked': ['fixed'], **model}, 'actions': []}


def story(names, beat='30'):
    data = load('operator_and_mark.json')
    poles, agents = cyclic.poles_from_beats(data)
    case = beats.to_case(data, beat)
    case['pairs'] = [dict(belief=q['belief'], truth=q['truth']) for q in data['pairs']]
    case['flips'] = names
    return case, poles, agents


class Store(unittest.TestCase):
    def setUp(self):
        self.engine, _ = load_case(small())
        self.flip = Flip(self.engine, ['warmth'])

    def test_nothing_to_turn_before_enough_has_built_up(self):
        self.assertEqual(self.flip.moves({'warmth': .2 + LEAST - .01}), [])

    def test_the_whole_store_is_turned_either_way(self):
        for now in (.6, .0):
            move, = self.flip.moves({'warmth': now})
            self.assertEqual(move.name, f'{NAME} warmth')
            self.assertAlmostEqual(now + move.deltas['warmth'], .2)
            self.assertAlmostEqual(self.flip.bonus(move), WEIGHT * abs(now - .2))

    def test_more_built_up_scores_higher_and_other_moves_get_nothing(self):
        low, high = (self.flip.moves({'warmth': v})[0] for v in (.5, .9))
        self.assertGreater(self.flip.bonus(high), self.flip.bonus(low))
        self.assertEqual(self.flip.bonus(self.engine.candidates()[0]), 0)

    def test_empty_after_turning(self):
        move, = self.flip.moves({'warmth': .8})
        self.flip.done(move, {'warmth': .3})
        self.assertEqual(self.flip.stored({'warmth': .3}), {'warmth': 0.})
        self.assertEqual(self.flip.moves({'warmth': .3}), [])

    def test_only_the_visible_side_can_turn(self):
        pairs = [{'belief': 'warmth', 'truth': 'heart'}]
        Flip(self.engine, ['warmth'], pairs)
        for name in ('heart', 'fixed', 'nobody'):
            with self.assertRaises(FlipError):
                Flip(self.engine, [name], pairs)
        engine, _ = load_case(small(manipulable=['heart']))
        with self.assertRaises(FlipError):
            Flip(engine, ['warmth'])


class Loops(unittest.TestCase):
    def check(self, trace):
        """Every turn follows a full store, reverses it, and empties it."""
        turned, stored = 0, None
        for t in (t for t in trace if t['executed']):
            k = t['flip']
            if k:
                turned += 1
                self.assertGreaterEqual(abs(stored[k]), LEAST - 1e-9)
                self.assertEqual(t['stored'][k], 0)
                self.assertTrue(t['action'].startswith(f'{NAME} {k}'))
            stored = t['stored']
        return turned

    def test_sesm(self):
        result = sesm.run(dict(load('domain_transfer.json'), flips=['optimization_pressure']), 50)
        self.assertGreater(self.check(result['trace']), 0)
        self.assertEqual(result['stop_reason'], 'exploration_saturated')

    def test_moods(self):
        for run in (cyclic.run, lunation.run):
            case, poles, agents = story(['b.expectation', 'b.lack', 'b.reads_sincerity'], '2')
            self.assertGreater(sum(self.check(run(case, poles, agents, seed=s, budget=20)['trace'])
                                   for s in range(4)), 0)

    def test_the_store_follows_the_reply_not_the_prediction(self):
        case = dict(load('domain_transfer.json'), flips=['optimization_pressure'])
        result = sesm.run(case, 50, reply=lambda row: {'actual': {}})
        self.assertEqual(self.check(result['trace']), 0)

    def test_the_partner_is_told_which_move_is_a_turn(self):
        seen = []
        case = dict(load('domain_transfer.json'), flips=['optimization_pressure'])
        sesm.run(case, 50, reply=lambda row: seen.append((row['action'], row['flip'])))
        self.assertIn((f'{NAME} optimization_pressure', 'optimization_pressure'), seen)
        self.assertIn(('accelerate', ''), seen)


if __name__ == '__main__':
    unittest.main()

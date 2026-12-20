import json
import unittest
from pathlib import Path
from sie.sesm import run, Learner, pattern, novelty, load_case
from sie import Action

class TestSESM(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((Path(__file__).parents[1]/'examples/explore.json').read_text(encoding='utf8'))

    def test_saturation(self):
        r = run(self.data)
        self.assertEqual(r['stop_reason'], 'exploration_saturated')
        self.assertEqual(r['trace'][-1]['low_streak'], 2)
        self.assertFalse(r['trace'][-1]['executed'])
        self.assertTrue(all(t['after']['職務意識']==1 for t in r['trace'] if t['executed']))

    def test_grace_period_skips_seen_patterns(self):
        r = run(self.data)
        executed = [t for t in r['trace'] if t['executed']]
        self.assertTrue(all(t['features']['structural'] > 0 for t in executed))
        self.assertTrue(any(t.get('held') for t in r['trace']))

    def test_alias(self):
        engine,_ = load_case(self.data)
        def changes(label, delta):
            return pattern(engine.state, engine.evaluate(Action(label, {'承認':delta})))
        known = [changes('a',.1)]
        self.assertEqual(novelty(changes('b',.3), known), 0)
        self.assertGreater(novelty(changes('a',-.1), known), 0)

    def test_feedback(self):
        model = Learner()
        first = run(self.data, 1, feedback=lambda r:1, learner=model)
        second = run(self.data, 1, learner=model)
        self.assertLess(second['trace'][0]['score'],first['trace'][0]['score'])
        self.assertEqual(model.count, 1)

    def test_stop(self):
        self.assertEqual(run(self.data,feedback=lambda r:'q')['stop_reason'],'user_stop')
        self.assertEqual(run(self.data,0)['stop_reason'],'budget_exhausted')

    def test_empty(self):
        self.data['model']={'locked':list(self.data['state']['values'])}
        self.assertEqual(run(self.data)['stop_reason'],'no_feasible_candidate')

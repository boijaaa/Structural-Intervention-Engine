import json
import unittest
from pathlib import Path
from sie.sesm import Learner, run

CASE = json.loads((Path(__file__).parents[1] / 'examples/domain_transfer.json').read_text(encoding='utf-8'))
EDGE_OPS = {'decouple_debt', 'couple_reduce_debt'}   # disconnect / connect+deltas


class LowRatingsDoNotStopEarly(unittest.TestCase):
    def test_all_low_ratings_keep_the_same_number_of_steps(self):
        first = run(CASE)['steps']
        learner = Learner()
        for _ in range(5):
            result = run(CASE, feedback=lambda row: 1, learner=learner)
        self.assertEqual(result['steps'], first)

    def test_liked_edge_operation_gets_chosen(self):
        # Rate by action name: feature keys cannot be used, because before the
        # fix every row carries 'connect' and 'disconnect' keys (value 0 or 1).
        def likes_edges(row):
            return 5 if row['action'] in EDGE_OPS else 1
        learner = Learner()
        for _ in range(3):
            run(CASE, feedback=likes_edges, learner=learner)
        executed = [t['action'] for t in run(CASE, learner=learner)['trace'] if t['executed']]
        self.assertIn('couple_reduce_debt', executed)
        self.assertTrue(all(a != b for a, b in zip(executed, executed[1:])), executed)


if __name__ == '__main__':
    unittest.main()

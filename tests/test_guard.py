import copy
import json
import unittest
from pathlib import Path
from sie.sesm import run

CASE = json.loads((Path(__file__).parents[1] / 'examples/quiet_watch.json').read_text(encoding='utf-8'))
LOUD = {'ask_directly', 'post_comment'}


def case(threat):
    data = copy.deepcopy(CASE)
    data['guard']['threat'] = threat
    return data


def executed(data):
    return [t['action'] for t in run(data)['trace'] if t['executed']]


class GuardTest(unittest.TestCase):
    def test_fear_leaves_only_quiet_moves(self):
        done = executed(case(.9))
        self.assertTrue(done)
        self.assertFalse(LOUD & set(done), done)

    def test_loud_moves_come_back_when_fear_drops(self):
        self.assertTrue(LOUD <= set(executed(case(0.))))

    def test_moves_are_lowered_not_removed(self):
        first = run(case(.9))['trace'][0]
        self.assertTrue(LOUD <= {name for name, _ in first['candidates']})
        self.assertAlmostEqual(dict(first['lowered'])['ask_directly'], .81)

    def test_no_guard_equals_zero_fear(self):
        data = case(0.)
        del data['guard']
        self.assertEqual(run(data), run(case(0.)))

    def test_automatic_moves_use_variable_echo(self):
        data = case(.9)
        data['guard']['echo'] = {'reading': 1.}
        self.assertIn('reading:+0.25', dict(run(data)['trace'][0]['lowered']))

    def test_bad_values_are_rejected(self):
        for guard in ({'threat': 1.5}, {'echo': {'nobody': .5}}):
            with self.assertRaises(ValueError):
                run(dict(CASE, guard=guard))


if __name__ == '__main__':
    unittest.main()

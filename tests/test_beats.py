import json
import unittest
from pathlib import Path
from sie.beats import (FORMAT, attach, operations_at, replay, report, split, text_fields,
                       to_case, validate)
from sie.cli import load_case

DATA = Path(__file__).parents[1] / 'examples' / 'operator_and_mark.json'


def tiny():
    """A full dataset, source text included, as it looks before split()."""
    return {
        'format': FORMAT,
        'actors': {'a': 'a', 'b': 'b', 'org': '組織'},
        'role_names': {'operator': '仕掛ける側', 'mark': '仕掛けられる側'},
        'default_operations': [{'operator': 'a', 'marks': ['b']}],
        'variables': {'x': {'initial': 1}, 'y': {'initial': 0, 'max': 4}},
        'rules': {'1': {'name': 'r', 'text': 'r'}},
        'pairs': [{'id': 'g', 'belief': 'y', 'truth': 'x'}],
        'edges': [{'source': 'x', 'target': 'y', 'weight': .5, 'rule': 1}],
        'actions': {'a.push': {'actor': 'a', 'changes': {'x': 2}}},
        'beats': [
            {'id': '1', 'kind': 'intervention', 'choice': {'actor': 'a', 'action': 'a.push'},
             'rules': [1], 'expected': {'x': 1}, 'actual': {'x': 2},
             'readings': [{'by': 'b', 'of': 'x', 'judgment': 'over', 'evidence': '押された'}],
             'landing': '押す', 'evidence': ['押す']},
            {'id': '2', 'kind': 'consequence', 'choice': None, 'actual': {'y': 1},
             'operations': [{'operator': 'org', 'marks': ['a', 'b']}],
             'delegation': {'type': 'pov_only', 'text': '動く'}, 'evidence': ['動く']},
        ]}


class TestOperatorAndMark(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(DATA.read_text(encoding='utf-8'))

    def test_dataset_is_valid(self):
        self.assertEqual(validate(self.data), [])

    def test_public_data_has_no_source_text(self):
        self.assertEqual(text_fields(self.data), [])

    def test_every_beat_is_an_unreviewed_candidate(self):
        self.assertTrue(all(b['review'] == 'unreviewed' and b['generated'] is None
                            for b in self.data['beats']))

    def test_replay_stays_on_the_scale(self):
        rows = replay(self.data)
        self.assertEqual(len(rows), len(self.data['beats']))
        self.assertEqual([r['id'] for r in rows if r['clamped']], [])

    def test_final_levels(self):
        after = replay(self.data)[-1]['after']
        self.assertEqual(after['a.stage'], 4)
        self.assertEqual(after['a.irritation'], 8)
        self.assertEqual(after['b.trust_org'], 5)
        self.assertEqual(after['b.report'], 3)

    def test_only_the_sincerity_gap_stays_open(self):
        gaps = replay(self.data)[-1]['gaps']
        self.assertEqual(gaps['readiness'], 0)
        self.assertEqual(gaps['side_op'], 0)
        self.assertGreater(gaps['sincerity'], 0)

    def test_the_organization_steps_in_as_operator(self):
        beats = {b['id']: b for b in self.data['beats']}
        self.assertEqual(operations_at(self.data, beats['2']), [{'operator': 'a', 'marks': ['b']}])
        self.assertIn({'operator': 'org', 'marks': ['a', 'b']}, operations_at(self.data, beats['37']))
        self.assertIn({'operator': 'a', 'marks': ['b']}, operations_at(self.data, beats['37']))

    def test_every_beat_exports_to_sie(self):
        for beat in self.data['beats']:
            case = to_case(self.data, beat['id'])
            engine, actions = load_case(case)
            ranked, rejected = engine.rank(actions)
            names = {e.action.name for e in ranked} | {n for n, _ in rejected}
            self.assertEqual(names, set(self.data['actions']))
            chosen = beat['choice']['action'] if beat['choice'] else None
            self.assertEqual(case['meta']['chosen'], chosen)

    def test_report_lists_every_beat(self):
        text = report(self.data)
        for beat in self.data['beats']:
            self.assertIn(f"### {beat['id']} ", text)


class TestFormat(unittest.TestCase):
    def test_quotes_must_match_the_source(self):
        self.assertEqual(validate(tiny(), '押された 押す 動く'), [])
        self.assertTrue(any('quote not found' in p for p in validate(tiny(), '押された 押す')))

    def test_split_and_attach_round_trip(self):
        public, private = split(tiny())
        self.assertEqual(text_fields(public), [])
        self.assertEqual(set(private['beats']), {'1', '2'})
        self.assertEqual(attach(public, private), tiny())

    def test_evidence_is_required_only_on_request(self):
        public, _ = split(tiny())
        self.assertEqual(validate(public), [])
        self.assertTrue(any('evidence is required' in p for p in validate(public, require_evidence=True)))

    def test_attach_rejects_mismatches(self):
        public, private = split(tiny())
        private['beats']['9'] = {'evidence': ['x']}
        with self.assertRaises(ValueError):
            attach(public, private)
        public, private = split(tiny())
        private['beats']['1']['readings'].append('余分')
        with self.assertRaises(ValueError):
            attach(public, private)

    def test_unknown_names_are_rejected(self):
        d = tiny()
        d['beats'][0]['choice']['action'] = 'a.pull'
        self.assertTrue(any('unknown action' in p for p in validate(d)))
        d = tiny()
        d['beats'][1]['actual'] = {'z': 1}
        self.assertTrue(any('unknown variable' in p for p in validate(d)))
        d = tiny()
        d['beats'][1]['choice'] = {'actor': 'a', 'action': 'a.push'}
        self.assertTrue(any('has no choice' in p for p in validate(d)))
        d = tiny()
        d['beats'][1]['operations'] = [{'operator': 'c', 'marks': ['b']}]
        self.assertTrue(any('unknown operator' in p for p in validate(d)))
        d = tiny()
        d['default_operations'] = [{'operator': 'a', 'marks': []}]
        self.assertTrue(any('at least one mark' in p for p in validate(d)))

    def test_locked_and_scale(self):
        d = tiny()
        d['locked'] = ['x']
        self.assertTrue(any('locked' in p for p in validate(d)))
        d = tiny()
        d['beats'][1]['actual'] = {'y': 5}
        self.assertTrue(any('larger than the scale' in p for p in validate(d)))

    def test_misses_result_in_and_clamp(self):
        d = tiny()
        d['beats'][0]['expected'] = {'x': -1}
        d['beats'][1]['actual'] = {'y': 4}
        d['beats'].append({'id': '3', 'kind': 'consequence', 'choice': None,
                           'actual': {'y': 1}, 'evidence': ['動く']})
        rows = replay(d)
        self.assertEqual(rows[0]['misses'], ['x'])
        self.assertEqual(rows[2]['clamped'], ['y'])
        d['beats'][0]['expected'] = {'y': 1}
        d['beats'][0]['result_in'] = '2'
        self.assertEqual(replay(d)[0]['misses'], [])

    def test_case_scales_levels(self):
        case = to_case(tiny(), '2')
        self.assertEqual(case['state']['values'], {'x': .3, 'y': 0.})
        self.assertEqual(case['actions'][0]['deltas'], {'x': .2})
        self.assertEqual(case['meta']['chosen'], None)
        self.assertEqual(case['meta']['operations'], [{'operator': 'org', 'marks': ['a', 'b']}])
        with self.assertRaises(ValueError):
            to_case(tiny(), '9')


if __name__ == '__main__':
    unittest.main()

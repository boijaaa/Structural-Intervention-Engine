import copy
import json
import tempfile
import unittest
from pathlib import Path

from sie import beats, cyclic, lunation, sesm
from sie.core import Action, Edge, Explorer, HoleError, Model, State
from sie.reply import Asker, OtherRun, parse, settle

ROOT = Path(__file__).parents[1]


def load(name):
    return json.loads((ROOT / 'examples' / name).read_text(encoding='utf-8'))


def story():
    data = load('operator_and_mark.json')
    poles, agents = cyclic.poles_from_beats(data)
    case = beats.to_case(data, '30')
    case['pairs'] = [dict(belief=q['belief'], truth=q['truth']) for q in data['pairs']]
    return case, poles, agents


class Parse(unittest.TestCase):
    def test_changes_words_and_scale(self):
        self.assertEqual(parse('b.lack+2 b.expectation-1 # 拾う', {'b.lack': 10, 'b.expectation': 4}),
                         {'actual': {'b.lack': .2, 'b.expectation': -.25}, 'words': '拾う'})

    def test_full_width_and_colon(self):
        self.assertEqual(parse('調査：＋０.２　負担-.1＃言葉'), {'actual': {'調査': .2, '負担': -.1}, 'words': '言葉'})

    def test_nothing_moved_differs_from_no_reply(self):
        self.assertEqual(parse('0'), {'actual': {}})
        self.assertIsNone(parse('  '))
        self.assertEqual(parse('q'), 'q')

    def test_bad_input(self):
        for line in ('x', 'x+1 x-1', '# 言葉だけ', '+1'):
            with self.assertRaises(ValueError):
                parse(line)


class Settle(unittest.TestCase):
    before = State({'x': .5, 'y': .5, 'z': .5, 'w': .5}, uncertainty={'x': .5})
    predicted = State({'x': .7, 'y': .6, 'z': .5, 'w': .4}, uncertainty={'x': .1})

    def test_reply_replaces_the_predicted_values(self):
        after, info = settle(self.before, self.predicted, {'actual': {'x': .1, 'y': -.2, 'z': .9}})
        self.assertEqual(after.values, {'x': .6, 'y': .3, 'z': 1., 'w': .5})
        self.assertEqual(after.uncertainty, {'x': .1})
        self.assertEqual((info['missed'], info['extra']), (['w', 'y'], ['z']))

    def test_a_tiny_prediction_is_not_a_miss(self):
        predicted = State({'x': .7, 'y': .501, 'z': .5, 'w': .5})
        info = settle(self.before, predicted, {'actual': {'x': .1}})[1]
        self.assertEqual((info['missed'], info['extra']), ([], []))

    def test_no_reply_keeps_the_prediction(self):
        self.assertIs(settle(self.before, self.predicted, None)[0], self.predicted)

    def test_unknown_locked_and_out_of_range(self):
        for actual, locked in (({'q': .1}, ()), ({'x': .1}, ('x',)), ({'x': 2.}, ())):
            with self.assertRaises(ValueError):
                settle(self.before, self.predicted, {'actual': actual}, locked)


class Loops(unittest.TestCase):
    def runs(self, reply):
        case, poles, agents = story()
        yield sesm.run(load('domain_transfer.json'), reply=reply)
        yield cyclic.run(case, poles, agents, seed=1, reply=reply)
        yield lunation.run(case, poles, agents, seed=1, reply=reply)

    def test_no_reply_gives_the_same_run(self):
        for plain, asked in zip(self.runs(None), self.runs(lambda row: None)):
            strip = [{k: v for k, v in t.items() if k != 'reply'} for t in asked['trace']]
            self.assertEqual(strip, plain['trace'])
            self.assertEqual(asked['steps'], plain['steps'])

    def test_next_move_starts_from_the_reply(self):
        def reply(row):
            k = next(iter(row['before']))
            return {'actual': {k: .1 if row['before'][k] < .5 else -.1}}
        for result in self.runs(reply):
            done = [t for t in result['trace'] if t['executed']]
            self.assertGreater(len(done), 1)
            for t, nxt in zip(done, done[1:]):
                self.assertEqual(t['after'], nxt['before'])
                self.assertNotEqual(t['after'], t['predicted'])

    def test_a_partner_who_never_moves_is_not_asked_forever(self):
        # Without link changes the same move always has the same shape, so it
        # must not come back. (After a link is cut it may, as a new shape.)
        case, poles, agents = story()
        for run in (cyclic.run, lunation.run):
            result = run(case, poles, agents, seed=1, reply=lambda row: {'actual': {}})
            names = [t['action'] for t in result['trace'] if t['executed']]
            self.assertGreater(len(names), 1)
            self.assertEqual(len(names), len(set(names)))
        result = sesm.run(load('domain_transfer.json'), 50, reply=lambda row: {'actual': {}})
        self.assertEqual(result['stop_reason'], 'exploration_saturated')

    def test_quit_does_not_execute_the_pending_move(self):
        for result in self.runs(lambda row: 'q'):
            self.assertEqual((result['stop_reason'], result['steps']), ('user_stop', 0))


class Ask(unittest.TestCase):
    def test_log_resumes_and_words_come_back(self):
        case, poles, agents = story()
        scale = {k: 10 for k in case['state']['values']}
        with tempfile.TemporaryDirectory() as folder:
            log, shown = Path(folder) / 'replies.jsonl', []
            show = lambda *a: shown.append(' '.join(map(str, a)))

            def play(*lines):
                lines = iter(lines)
                asker = Asker(log, scale, case['model']['locked'], lambda _: next(lines), show)
                return cyclic.run(case, poles, agents, seed=1, reply=asker)
            first = play('nobody+1', 'org.side_op-1', 'b.lack+2 # 拾った', 'q')
            self.assertEqual(first['steps'], 1)
            self.assertEqual(first['trace'][0]['reply'], {'actual': {'b.lack': .2}, 'words': '拾った'})
            self.assertIn('前に拾った言葉: 「拾った」', shown)
            second = play('0', 'q')
            self.assertEqual(second['steps'], 2)
            self.assertEqual(second['trace'][0], first['trace'][0])
            with self.assertRaisesRegex(OtherRun, '別の条件'):
                cyclic.run(case, poles, agents, seed=2, reply=Asker(log, scale, show=show))


class Holes(unittest.TestCase):
    HOLES = ['a.sincerity', 'b.readiness']

    def play(self, reply, holes=None):
        case, poles, agents = story()
        case['holes'] = self.HOLES if holes is None else holes
        for run in (cyclic.run, lunation.run):
            yield [t for t in run(case, poles, agents, seed=1, reply=reply)['trace'] if t['executed']]

    def test_blank_is_the_opposite_of_observe(self):
        engine = Explorer(Model(State({'x': .5, 'y': .5}, (Edge('x', 'y', .5),), {'x': .2})))
        after = engine.predict(Action('m', {'y': .1}, blank={'x': 1.})).state
        self.assertEqual(after.uncertainty['x'], 1.)
        self.assertEqual(after.values['x'], .5)

    def test_opening_scores_by_how_far_it_would_ripple(self):
        engine = Explorer(Model(State({'x': .5, 'y': .5, 'z': .5},
                                      (Edge('x', 'y', .8), Edge('y', 'z', .8)))))
        self.assertGreater(engine.reach('x'), engine.reach('y'))
        self.assertGreater(engine.reach('y'), engine.reach('z'))
        plain, holed = (engine.evaluate(Action('m', {'z': .1}, blank=b)) for b in ({}, {'x': 1.}))
        self.assertNotIn('opening', plain.metrics)
        self.assertAlmostEqual(holed.metrics['opening'], engine.reach('x'))
        self.assertGreater(holed.score, plain.score)

    def test_a_filled_hole_closes_and_can_be_opened_again(self):
        def fill(row):
            return {'actual': {h: .1 if row['before'][h] < .9 else -.1 for h in row['holes']}}
        for done in self.play(fill):
            opened = [t['action'].split(' ?')[1] for t in done if ' ?' in t['action']]
            self.assertGreater(len(opened), len(set(opened)))
            for t in done:
                self.assertEqual(t['open_holes'], [])
                if ' ?' in t['action']:
                    self.assertIn(t['action'].split(' ?')[1], t['filled'])

    def test_an_ignored_hole_stays_open_and_is_never_stated(self):
        actions = load('operator_and_mark.json')['actions']
        for reply in (lambda row: {'actual': {}}, None):
            for done in self.play(reply):
                opened = set()
                for t in done:
                    name, _, hole = t['action'].partition(' ?')
                    said = set(actions[name]['changes']) if name in actions else {name.rsplit(':', 1)[0]}
                    self.assertFalse(said & opened, t['action'])
                    opened |= {hole} - {''}
                    self.assertEqual(t['open_holes'], sorted(opened))

    def test_a_hole_is_neither_missed_nor_extra(self):
        before = State({'x': .5, 'y': .5})
        predicted = State({'x': .8, 'y': .5}, uncertainty={'x': 1.})
        info = settle(before, predicted, {'actual': {}})[1]
        self.assertEqual((info['missed'], info['extra'], info['filled']), ([], [], {}))
        after, info = settle(before, predicted, {'actual': {'x': 0.}})
        self.assertEqual((info['filled'], after.uncertainty['x']), ({'x': 0.}, 0.))

    def test_unknown_and_locked_holes(self):
        for hole in ('nobody', 'org.side_op'):
            with self.assertRaises(HoleError):
                list(self.play(None, [hole]))

    def test_sesm_stops_with_holes(self):
        case = dict(load('domain_transfer.json'), holes=['technical_debt'])
        for reply in (None, lambda row: {'actual': {h: .1 for h in row['holes']}}):
            result = sesm.run(case, 50, reply=reply)
            self.assertEqual(result['stop_reason'], 'exploration_saturated')
            self.assertTrue(any(t['executed'] and ' ?' in t['action'] for t in result['trace']))


class Generated(unittest.TestCase):
    def setUp(self):
        self.data = load('operator_and_mark.json')
        self.beat = next(b for b in self.data['beats'] if b['id'] == '29')
        self.beat['generated'] = {'by': 'gemini', 'actual': {'b.lack': 3}, 'words': '拾った'}

    def test_valid_and_off_by_default(self):
        self.assertEqual(beats.validate(self.data), [])
        self.assertEqual(beats.replay(self.data), beats.replay(load('operator_and_mark.json')))

    def test_reply_takes_the_place_of_the_coded_changes(self):
        row = next(r for r in beats.replay(self.data, True) if r['id'] == '29')
        moved = {k: v - row['before'][k] for k, v in row['after'].items() if v != row['before'][k]}
        self.assertEqual(moved, {'b.lack': 3})
        self.assertEqual(beats.to_case(self.data, '30', True)['state']['values']['b.lack'],
                         row['after']['b.lack'] / 10)

    def test_problems(self):
        for reply in ({}, {'actual': {'nobody': 1}}, {'actual': {'org.side_op': 1}},
                      {'actual': {}, 'text': '全文'}, {'actual': {}, 'by': 3}):
            self.beat['generated'] = reply
            self.assertTrue(beats.validate(self.data), reply)

    def test_words_never_reach_the_public_file(self):
        before = copy.deepcopy(self.data)
        public, private = beats.split(self.data)
        self.assertNotIn('拾った', json.dumps(public, ensure_ascii=False))
        self.assertEqual(beats.text_fields(self.data), ['beat 29: generated.words'])
        self.assertEqual(beats.attach(public, private), before)

    def test_report(self):
        text = beats.report(self.data, generated=True)
        self.assertIn('- AIの返事(gemini)：bの不足 +3', text)
        self.assertIn('- AIの返事：1/39', text)


if __name__ == '__main__':
    unittest.main()

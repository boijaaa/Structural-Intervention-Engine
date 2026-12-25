import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from sie.cli import load_case
from sie.core import HoleError
from sie.recast import ASIS, compare, main, run, versions
from sie.reply import Asker

ROOT = Path(__file__).parents[1]


def case(**extra):
    return {'state': {'values': {'a.mood': .5, 'b.mood': .5, 'b.work': .5, 'c.rest': .5},
                      'edges': [{'source': 'a.mood', 'target': 'b.work', 'weight': .9},
                                {'source': 'b.mood', 'target': 'b.work', 'weight': -.9}]},
            'model': {'manipulable': ['a.mood'], **extra},
            'actions': [{'name': 'push', 'deltas': {'a.mood': .3}}]}


def setup(**extra):
    engine, actions = load_case(case(**extra))
    return engine, actions[0]


class Versions(unittest.TestCase):
    def names(self, **changes):
        return [v[0] for v in versions(*setup(), **changes)]

    def test_each_version_changes_one_thing(self):
        self.assertEqual(self.names(holes=['b.mood'], cuts=[('a.mood', 'b.work')], cast=True, say=['英語']),
                         [ASIS, '伏せる b.mood', '切る a.mood→b.work', '替える a→b', '言い方 英語'])

    def test_wording_alone_needs_no_plain_version(self):
        self.assertEqual(self.names(say=['主語なし', '私が', '私が']), ['言い方 主語なし', '言い方 私が'])

    def test_what_the_move_states_cannot_be_left_unsaid(self):
        self.assertEqual(self.names(holes=['a.mood']), [ASIS])

    def test_bad_choices(self):
        with self.assertRaises(ValueError):
            self.names(cuts=[('b.work', 'a.mood')])
        with self.assertRaises(HoleError):
            self.names(holes=['nobody'])

    def test_a_locked_role_is_not_recast(self):
        engine, action = setup(locked=['b.mood'], manipulable=['a.mood'])
        self.assertEqual([v[0] for v in versions(engine, action, cast=True)], [ASIS])


class Compare(unittest.TestCase):
    def test_rarest_first(self):
        found = compare({'x': {'k': '+', 'm': '+'}, 'y': {'k': '+'}, 'z': {'k': '-'}})
        self.assertEqual([(c['variable'], c['direction'], c['versions']) for c in found],
                         [('k', '-', ['z']), ('m', '+', ['x']), ('k', '+', ['x', 'y'])])

    def test_simulated_differences(self):
        engine, action = setup()
        before = engine.state
        result = run(engine, action, cuts=[('a.mood', 'b.work')], cast=True)
        by = {r['version']: r for r in result['versions']}
        self.assertEqual(by['切る a.mood→b.work']['only_missing'], [])
        self.assertEqual(sorted(by['替える a→b']['only_here']), ['b.mood+', 'b.work-'])
        self.assertEqual(by['替える a→b']['only_missing'], ['a.mood+'])
        self.assertIs(engine.state, before)

    def test_replies_are_compared_and_silence_is_left_out(self):
        replies = {'主語なし': {'actual': {'b.mood': .1, 'c.rest': .1}, 'words': '拾った'},
                   '私が': {'actual': {'b.mood': .1}}, '英語': {'actual': {}}, '無言': None}
        engine, action = setup()
        result = run(engine, action, lambda row: replies[row['action'].split('言い方 ')[1][:-1]],
                     say=list(replies))
        by = {r['version'][4:]: r for r in result['versions']}
        self.assertEqual(result['compared'], 3)
        self.assertEqual(by['主語なし']['only_here'], ['c.rest+'])
        self.assertEqual(by['英語']['only_missing'], ['b.mood+'])
        self.assertEqual((by['無言']['counted'], by['無言']['only_missing']), (False, []))

    def test_quitting_keeps_what_was_answered(self):
        engine, action = setup()
        answers = iter([{'actual': {'b.mood': .1}}, 'q'])
        result = run(engine, action, lambda row: next(answers), say=['x', 'y', 'z'])
        self.assertEqual((result['stopped'], result['compared']), (True, 1))
        self.assertEqual(result['versions'][0]['only_here'], [])


class Terminal(unittest.TestCase):
    def test_words_of_one_version_are_not_shown_in_the_next(self):
        shown, lines = [], iter(['b.mood+.1 # ひみつ', '0'])
        with tempfile.TemporaryDirectory() as folder:
            asker = Asker(Path(folder) / 'r.jsonl', read=lambda _: next(lines),
                          show=lambda *a: shown.append(' '.join(map(str, a))), carry=False, unit='版目')
            run(*setup(), asker, say=['x', 'y'])
        self.assertFalse(any('ひみつ' in line for line in shown))
        self.assertIn('2版目', ' '.join(shown))

    def call(self, *args):
        with tempfile.TemporaryDirectory() as folder:
            path, out, err = Path(folder) / 'case.json', io.StringIO(), io.StringIO()
            path.write_text(json.dumps(case()), encoding='utf-8')
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    main([str(path), '--output', str(Path(folder) / 'o.json'),
                          '--reply-log', str(Path(folder) / 'r.jsonl'), *args])
                except SystemExit:
                    return err.getvalue()
        return out.getvalue()

    def test_default_run_and_messages(self):
        self.assertIn('■ 替える a→b: ここだけ b.mood+ b.work-', self.call('--move', 'push'))
        self.assertIn('--reply と一緒に', self.call('--say', 'x'))
        self.assertIn('どこを変えるか', self.call('--reply'))
        self.assertIn('その手はありません', self.call('--move', 'zzz'))
        self.assertIn('ない矢印', self.call('--move', 'push', '--cut', 'b.work,a.mood'))


if __name__ == '__main__':
    unittest.main()

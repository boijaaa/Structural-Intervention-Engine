"""Regression tests: input files survive, bad input is reported, labels are exact."""
import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from sie import Action, Edge, Explorer, Model, State, beats, cli, sesm
from sie.sesm import novelty, pattern
from test_beats import tiny

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / 'examples' / 'explore.json'


class TempDir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name, data):
        path = self.dir / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return path

    def call(self, main, *args, answers=()):
        """Run a command line entry point; return (exit code, stderr)."""
        err = io.StringIO()
        with mock.patch('sys.argv', ['sie', *map(str, args)]), \
                mock.patch('builtins.input', side_effect=list(answers)), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            try:
                code = main()
            except SystemExit as stop:
                code = stop.code
        return code or 0, err.getvalue()


class CliFiles(TempDir):
    def test_output_must_not_overwrite_the_case(self):
        path = self.dir / 'case.json'
        path.write_bytes(CASE.read_bytes())
        code, _ = self.call(cli.main, path, '--output', path)
        self.assertEqual(code, 2)
        self.assertEqual(path.read_bytes(), CASE.read_bytes())


class SesmFiles(TempDir):
    def test_missing_folders_are_created(self):
        log, out = self.dir / 'logs' / 'r.jsonl', self.dir / 'runs' / 'a' / 't.json'
        self.call(sesm.main, CASE, '--rate', '--log', log, '--output', out, answers=['4', 'q'])
        self.assertEqual(len(log.read_text(encoding='utf-8').splitlines()), 1)
        self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['stop_reason'], 'user_stop')

    def test_log_is_readable_when_a_name_has_a_unicode_line_separator(self):
        for separator in ('\u2028', '\x85'):
            with self.subTest(separator=ascii(separator)):
                case = self.write('case.json', {'state': {'values': {f'a{separator}b': .5, 'c': .5}}})
                log, out = self.dir / f'{ord(separator)}.jsonl', self.dir / 't.json'
                self.call(sesm.main, case, '--rate', '--log', log, '--output', out, answers=['4', 'q'])
                self.call(sesm.main, case, '--log', log, '--output', out)
                self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['ratings_seen'], 1)


class Engine(unittest.TestCase):
    def test_integer_and_float_weights_are_the_same_pattern(self):
        engine = Explorer(Model(State({'a': .2, 'b': .2})))
        one, same = (pattern(engine.state, engine.evaluate(Action('link', connect=(Edge('a', 'b', w),))))
                     for w in (1, 1.0))
        self.assertEqual(novelty(same, [one]), 0)

    def test_booleans_are_not_numbers(self):
        with self.assertRaises(ValueError):
            Model(State({'a': True}))
        with self.assertRaises(ValueError):
            Edge('a', 'b', True)

    def test_candidate_names_show_the_real_step(self):
        engine = Explorer(Model(State({'a': .5})))
        def names(step):
            return [a.name for a in engine.candidates(step)]
        self.assertEqual(names(.25), ['a:-0.25', 'a:+0.25'])
        self.assertEqual(names(.5), ['a:-0.50', 'a:+0.50'])
        self.assertEqual(names(.125), ['a:-0.125', 'a:+0.125'])
        self.assertEqual(names(.001), ['a:-0.001', 'a:+0.001'])

    def test_a_second_run_leaves_the_first_result_alone(self):
        engine = Explorer(Model(State({'a': .5})))
        first = engine.run(budget=1, threshold=-1)
        saved = copy.deepcopy(first)
        engine.run(budget=1, threshold=-1)
        self.assertEqual(first, saved)


class BeatsInput(TempDir):
    def assertProblem(self, data, text, **kwargs):
        found = beats.validate(data, **kwargs)
        self.assertTrue(any(text in p for p in found), found)

    def test_evidence_must_be_a_list(self):
        # A bare string used to be checked one character at a time, so a quote
        # that is not in the source passed.
        data = tiny()
        data['beats'][0]['evidence'] = 'す押'
        self.assertProblem(data, 'evidence must be a list', source='押された 押す 動く')

    def test_pairs_need_unique_ids(self):
        data = tiny()
        del data['pairs'][0]['id']
        self.assertProblem(data, 'pair id')
        data = tiny()
        data['pairs'].append(dict(data['pairs'][0]))
        self.assertProblem(data, 'pair ids must be unique')

    def test_bad_max_is_reported_not_raised(self):
        data = tiny()
        data['variables']['x']['max'] = '10'
        self.assertProblem(data, 'max must be a positive integer')

    def test_evidence_for_a_dataset_with_a_missing_id_is_reported(self):
        public, private = beats.split(tiny())
        del public['beats'][1]['id']
        del private['beats']['2']
        code, err = self.call(beats.main, self.write('d.json', public),
                              '--evidence', self.write('e.json', private))
        self.assertEqual(code, 2)
        self.assertIn('id must be a non-empty string', err)

    def test_split_without_text_keeps_existing_evidence(self):
        public, private = beats.split(tiny())
        data, evidence = self.write('d.json', public), self.write('private.json', private)
        new = self.dir / 'public.json'
        code, err = self.call(beats.main, data, '--split', new, evidence)
        self.assertEqual(code, 2)
        self.assertIn('no source text', err)
        self.assertEqual(json.loads(evidence.read_text(encoding='utf-8')), private)
        self.assertFalse(new.exists())

    def test_split_with_text_may_replace_evidence(self):
        _, private = beats.split(tiny())
        evidence = self.write('private.json', {'old': 1})
        code, _ = self.call(beats.main, self.write('full.json', tiny()),
                            '--split', self.dir / 'public.json', evidence)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(evidence.read_text(encoding='utf-8')), private)


if __name__ == '__main__':
    unittest.main()

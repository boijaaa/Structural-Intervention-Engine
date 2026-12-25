"""Hand-coded beat datasets for SIE (format sie-beats/0.1). Standard library only.

A dataset records each numbered instruction (beat) of a story outline: who is
working on whom (operations), the chosen intervention, the expected and actual
changes, and the readings between the people. Values are integer levels on a
per-variable scale. replay() adds the coded changes to the initial levels in
order; to_case() turns the state just before a beat into an SIE case for
sie.cli and sie.sesm. The coded values are reviewable candidates, not
observations, and nothing here infers them from text.

A beat's "generated" holds what an AI actually did with the instruction, coded
by hand in the same units: {"by": "model name", "actual": {"b.lack": 2},
"words": "a phrase worth picking up"}. null means no reply yet. By default
replay() and to_case() keep using the coded actual changes; with generated=True
(--generated) a filled reply takes their place.

Source text never goes into a public dataset. Quotes, landings, key lines,
delegated instructions and notes live in a separate evidence file that stays
out of the repository: split() takes the text out, attach() merges it back for
review. The words of a reply are treated the same way.

    python -m sie.beats examples/operator_and_mark.json -o review.md
    python -m sie.beats examples/operator_and_mark.json --evidence private.json --source outline.txt -o review.md
    python -m sie.beats examples/operator_and_mark.json --case 30 -o case30.json
    python -m sie.beats full.json --generated --case 30 -o case30.json
    python -m sie.beats full.json --split public.json private.json
"""
import argparse
import copy
import json
import sys
from pathlib import Path

FORMAT = 'sie-beats/0.1'
EVIDENCE_FORMAT = 'sie-beats-evidence/0.1'
KINDS = {'intervention': '介入', 'decision': '決断', 'interruption': '割り込み',
         'reveal': '判明', 'consequence': '結果', 'setup': '準備', 'stub': '未記入'}
NEEDS_CHOICE = {'intervention', 'decision', 'interruption', 'reveal'}
NO_CHOICE = {'consequence', 'stub'}
JUDGMENTS = {'accurate': '正確', 'over': '過大', 'under': '過小',
             'unknown': '読めない', 'wrong_cause': '原因の取り違え'}
REVIEWS = {'unreviewed', 'confirmed', 'revised', 'rejected'}
DELEGATIONS = {'request': 'AIへの依頼', 'reference': '参照の指定', 'pov_only': '視点だけ指定'}
BASES = {'text', 'implied'}
TEXT_FIELDS = ('evidence', 'landing', 'key_line', 'notes')


def _sign(x):
    return (x > 0) - (x < 0)


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _scale(data):
    return {k: v.get('max', 10) for k, v in data.get('variables', {}).items()}


def _quotes(beat):
    evidence = beat.get('evidence', [])
    if isinstance(evidence, list):
        yield from evidence
    for reading in beat.get('readings', []):
        if 'evidence' in reading:
            yield reading['evidence']
    for field in ('landing', 'key_line'):
        if field in beat:
            yield beat[field]
    if 'text' in beat.get('delegation', {}):
        yield beat['delegation']['text']


def _generated(beat):
    """The coded reply of the AI, or an empty dict when there is none yet."""
    return beat.get('generated') or {}


def _changes(beat, generated=False):
    reply = _generated(beat)
    return reply['actual'] if generated and reply else beat.get('actual', {})


def operations_at(data, beat):
    """Who works on whom in this beat: the beat's own list or the default."""
    return beat.get('operations', data.get('default_operations', []))


def text_fields(data):
    """Source-text fields present in a dataset; empty for a public one."""
    found = []
    for beat in data.get('beats', []):
        where = f"beat {beat.get('id')}"
        found += [f'{where}: {field}' for field in TEXT_FIELDS if field in beat]
        if 'text' in beat.get('delegation', {}):
            found.append(f'{where}: delegation.text')
        if 'words' in _generated(beat):
            found.append(f'{where}: generated.words')
        found += [f'{where}: readings[{i}].evidence'
                  for i, r in enumerate(beat.get('readings', [])) if 'evidence' in r]
    return found


def split(data):
    """Return (public, private): the dataset without source text, and the text."""
    public = copy.deepcopy(data)
    private = {'format': EVIDENCE_FORMAT, 'beats': {}}
    for beat in public.get('beats', []):
        entry = {field: beat.pop(field) for field in TEXT_FIELDS if field in beat}
        if 'text' in beat.get('delegation', {}):
            entry['delegation'] = beat['delegation'].pop('text')
        if 'words' in _generated(beat):
            entry['generated'] = beat['generated'].pop('words')
        quotes = [r.pop('evidence', None) for r in beat.get('readings', [])]
        if any(q is not None for q in quotes):
            entry['readings'] = quotes
        if entry:
            private['beats'][beat['id']] = entry
    return public, private


def attach(data, private):
    """Merge an evidence file into a copy of a public dataset."""
    if private.get('format') != EVIDENCE_FORMAT:
        raise ValueError(f'evidence file: expected {EVIDENCE_FORMAT}')
    merged = copy.deepcopy(data)
    beats = {b.get('id'): b for b in merged.get('beats', [])}
    for beat_id, entry in private.get('beats', {}).items():
        if beat_id not in beats:
            raise ValueError(f'evidence for an unknown beat {beat_id}')
        beat = beats[beat_id]
        for field in TEXT_FIELDS:
            if field in entry:
                beat[field] = entry[field]
        if 'delegation' in entry:
            if 'delegation' not in beat:
                raise ValueError(f'beat {beat_id}: delegation text without a delegation')
            beat['delegation']['text'] = entry['delegation']
        if 'generated' in entry:
            if not _generated(beat):
                raise ValueError(f'beat {beat_id}: reply words without a reply')
            beat['generated']['words'] = entry['generated']
        quotes = entry.get('readings', [])
        if len(quotes) > len(beat.get('readings', [])):
            raise ValueError(f'beat {beat_id}: more reading quotes than readings')
        for reading, quote in zip(beat.get('readings', []), quotes):
            if quote is not None:
                reading['evidence'] = quote
    return merged


def validate(data, source=None, require_evidence=False):
    """Return a list of problems; an empty list means the dataset is usable.

    Quotes that are present must occur verbatim in the source text, if given.
    require_evidence demands quotes for every beat (use it after attach())."""
    problems = []

    def bad(where, message):
        problems.append(f'{where}: {message}')

    if data.get('format') != FORMAT:
        bad('format', f'expected {FORMAT}')
    variables = data.get('variables') or {}
    if not variables:
        bad('variables', 'at least one variable is required')
    for name, spec in variables.items():
        top = spec.get('max', 10)
        if not _is_int(top) or top < 1:
            bad(name, 'max must be a positive integer')
            continue
        start = spec.get('initial')
        if not _is_int(start) or not 0 <= start <= top:
            bad(name, f'initial must be an integer in 0..{top}')
    scale = _scale(data)
    actors = data.get('actors') or {}
    locked = set(data.get('locked', []))
    for name in sorted(locked - set(variables)):
        bad('locked', f'unknown variable {name}')
    rules = {str(k) for k in data.get('rules', {})}

    def changes(where, mapping):
        if not isinstance(mapping, dict):
            bad(where, 'changes must be an object')
            return
        for k, d in mapping.items():
            if k not in variables:
                bad(where, f'unknown variable {k}')
            elif not _is_int(d) or d == 0:
                bad(where, f'{k}: change must be a non-zero integer')
            elif _is_int(scale[k]) and abs(d) > scale[k]:
                bad(where, f'{k}: change is larger than the scale')
            elif k in locked:
                bad(where, f'{k} is locked')

    def operations(where, items):
        if not isinstance(items, list) or not items:
            bad(where, 'operations must be a non-empty list')
            return
        for op in items:
            if op.get('operator') not in actors:
                bad(where, f"unknown operator {op.get('operator')}")
            marks = op.get('marks')
            if not isinstance(marks, list) or not marks:
                bad(where, 'an operation needs at least one mark')
                continue
            for mark in marks:
                if mark not in actors:
                    bad(where, f'unknown mark {mark}')

    if 'default_operations' in data:
        operations('default_operations', data['default_operations'])
    actions = data.get('actions') or {}
    for name, spec in actions.items():
        if spec.get('actor') not in actors:
            bad(name, 'unknown actor')
        if not spec.get('changes'):
            bad(name, 'an action needs at least one change')
        changes(name, spec.get('changes', {}))
        cost = spec.get('cost', .05)
        if not isinstance(cost, (int, float)) or isinstance(cost, bool) or not 0 <= cost <= 1:
            bad(name, 'cost must be in 0..1')
    pairs = data.get('pairs', [])
    for pair in pairs:
        if not isinstance(pair.get('id'), str) or not pair.get('id'):
            bad('pairs', 'pair id must be a non-empty string')
        for side in ('belief', 'truth'):
            if pair.get(side) not in variables:
                bad(f"pair {pair.get('id')}", f'unknown {side} variable')
    pair_ids = [p.get('id') for p in pairs]
    if any(pair_ids.count(i) > 1 for i in pair_ids):
        bad('pairs', 'pair ids must be unique')
    seen = set()
    for edge in data.get('edges', []):
        key = (edge.get('source'), edge.get('target'))
        where = f'edge {key[0]}->{key[1]}'
        if not set(key) <= set(variables):
            bad(where, 'unknown endpoint')
        weight = edge.get('weight')
        if not isinstance(weight, (int, float)) or isinstance(weight, bool) or not -1 <= weight <= 1:
            bad(where, 'weight must be in -1..1')
        if key in seen:
            bad(where, 'duplicate edge')
        seen.add(key)
        if 'rule' in edge and str(edge['rule']) not in rules:
            bad(where, 'unknown rule')

    beats = data.get('beats') or []
    if not beats:
        bad('beats', 'at least one beat is required')
    ids = [b.get('id') for b in beats]
    if len(set(ids)) != len(ids):
        bad('beats', 'beat ids must be unique')
    for beat in beats:
        where = f"beat {beat.get('id')}"
        if not isinstance(beat.get('id'), str) or not beat.get('id'):
            bad(where, 'id must be a non-empty string')
        kind = beat.get('kind')
        if kind not in KINDS:
            bad(where, f'unknown kind {kind}')
        choice = beat.get('choice')
        if kind in NEEDS_CHOICE and not choice:
            bad(where, 'this kind needs a choice')
        if kind in NO_CHOICE and choice:
            bad(where, 'this kind has no choice')
        if choice:
            action = actions.get(choice.get('action'))
            if action is None:
                bad(where, f"unknown action {choice.get('action')}")
            elif choice.get('actor') != action.get('actor'):
                bad(where, 'choice actor does not match the action')
        for name in beat.get('also', []):
            if name not in actions:
                bad(where, f'unknown action {name}')
        for rule in beat.get('rules', []):
            if str(rule) not in rules:
                bad(where, f'unknown rule {rule}')
        if 'operations' in beat:
            operations(where, beat['operations'])
        changes(where + ' actual', beat.get('actual', {}))
        if 'expected' in beat:
            changes(where + ' expected', beat['expected'])
        if beat.get('expected_basis', 'text') not in BASES:
            bad(where, 'expected_basis must be text or implied')
        if 'result_in' in beat and beat['result_in'] not in ids:
            bad(where, 'result_in names an unknown beat')
        for reading in beat.get('readings', []):
            if reading.get('by') not in actors:
                bad(where, 'reading by an unknown actor')
            if reading.get('of') not in variables:
                bad(where, 'reading of an unknown variable')
            if reading.get('judgment') not in JUDGMENTS:
                bad(where, f"unknown judgment {reading.get('judgment')}")
        for actor in beat.get('pov', []):
            if actor not in actors:
                bad(where, f'unknown pov {actor}')
        if 'delegation' in beat and beat['delegation'].get('type') not in DELEGATIONS:
            bad(where, 'unknown delegation type')
        if beat.get('review', 'unreviewed') not in REVIEWS:
            bad(where, 'unknown review state')
        reply = beat.get('generated')
        if reply is not None and not isinstance(reply, dict):
            bad(where, 'generated must be null or an object')
        elif reply is not None:
            if 'actual' not in reply:
                bad(where, 'generated needs actual ({} when nothing moved)')
            changes(where + ' generated', reply.get('actual', {}))
            for name in sorted(set(reply) - {'by', 'actual', 'words'}):
                bad(where, f'generated: unknown field {name}')
            for name in ('by', 'words'):
                if name in reply and (not isinstance(reply[name], str) or not reply[name]):
                    bad(where, f'generated: {name} must be a non-empty string')
        if not isinstance(beat.get('evidence', []), list):
            bad(where, 'evidence must be a list of quotes')
        if require_evidence and not beat.get('evidence'):
            bad(where, 'evidence is required')
        for quote in _quotes(beat):
            if not isinstance(quote, str) or not quote:
                bad(where, 'quotes must be non-empty strings')
            elif source is not None and quote not in source:
                bad(where, f'quote not found in source: {quote}')
    return problems


def replay(data, generated=False):
    """Add the coded actual changes in order. One row per beat.

    With generated=True a beat whose reply is filled in uses the reply instead.

    Each row has the levels before and after the beat, the variables that had
    to be clamped to the scale, the belief-minus-truth gaps after the beat, and
    for interventions the expected variables whose sign the result missed."""
    scale = _scale(data)
    levels = {k: v['initial'] for k, v in data['variables'].items()}
    actual = {b['id']: _changes(b, generated) for b in data['beats']}
    rows = []
    for beat in data['beats']:
        before = dict(levels)
        clamped = []
        for k, d in actual[beat['id']].items():
            raw = levels[k] + d
            levels[k] = min(scale[k], max(0, raw))
            if levels[k] != raw:
                clamped.append(k)
        gaps = {p['id']: levels[p['belief']] - levels[p['truth']] for p in data.get('pairs', [])}
        misses = []
        if beat['kind'] == 'intervention' and beat.get('expected'):
            result = actual[beat.get('result_in', beat['id'])]
            misses = [k for k, d in beat['expected'].items() if _sign(result.get(k, 0)) != _sign(d)]
        rows.append({'id': beat['id'], 'before': before, 'after': dict(levels),
                     'clamped': clamped, 'gaps': gaps, 'misses': misses})
    return rows


def to_case(data, beat_id, generated=False):
    """SIE case for the state just before the named beat.

    Levels become level/max, action changes become change/max. The vocabulary
    is the candidate set; meta records the coded choice and operations."""
    ids = [b['id'] for b in data['beats']]
    if beat_id not in ids:
        raise ValueError(f'unknown beat {beat_id}')
    index = ids.index(beat_id)
    beat = data['beats'][index]
    before = replay(data, generated)[index]['before']
    scale = _scale(data)
    locked = set(data.get('locked', []))
    actions, manipulable = [], set()
    for name, spec in data['actions'].items():
        deltas = {k: d / scale[k] for k, d in spec['changes'].items()}
        manipulable.update(deltas)
        actions.append({'name': name, 'deltas': deltas, 'cost': spec.get('cost', .05)})
    model = dict(data.get('sie', {}))
    model.update(locked=sorted(locked), manipulable=sorted(manipulable - locked))
    choice = beat.get('choice')
    return {'state': {'values': {k: before[k] / scale[k] for k in scale},
                      'edges': [{'source': e['source'], 'target': e['target'], 'weight': e['weight']}
                                for e in data.get('edges', [])]},
            'model': model,
            'actions': actions,
            'meta': {'format': FORMAT, 'beat': beat_id,
                     'chosen': choice['action'] if choice else None,
                     'operations': copy.deepcopy(operations_at(data, beat))}}


def report(data, quotes_checked=False, generated=False):
    """Markdown review sheet in Japanese."""
    variables, actions = data['variables'], data['actions']
    actors, rules = data.get('actors', {}), data.get('rules', {})
    pairs = data.get('pairs', [])
    beats, rows = data['beats'], replay(data, generated)

    def name(k):
        return variables[k].get('label', k)

    def who(actor):
        return actors.get(actor, actor)

    def listing(mapping):
        return '、'.join(f'{name(k)} {d:+d}' for k, d in mapping.items()) or 'なし'

    def act(action_id):
        spec = actions[action_id]
        return f"{who(spec['actor'])}「{spec.get('label', action_id)}」"

    def ops(items):
        return '、'.join(f"{who(op['operator'])}→{'・'.join(who(m) for m in op['marks'])}" for op in items)

    kinds = {}
    for beat in beats:
        kinds[beat['kind']] = kinds.get(beat['kind'], 0) + 1
    confirmed = sum(b.get('review') == 'confirmed' for b in beats)
    if not text_fields(data):
        quotes = 'なし(公開用のデータ)'
    else:
        quotes = 'あり・原文と照合済み' if quotes_checked else 'あり・未照合(--source で照合できる)'
    roles = data.get('role_names', {})
    out = [f"# {data.get('title', 'beats')}", '',
           f"- 番号：{len(beats)}件(" + '、'.join(f'{KINDS[k]}{n}' for k, n in kinds.items()) + ')',
           f'- 確認済み：{confirmed}/{len(beats)}',
           f'- 引用：{quotes}']
    replied = sum(bool(_generated(b)) for b in beats)
    if replied:
        source = 'AIの返事(ない番号は符号化した実際)' if generated else '符号化した実際'
        out += [f'- AIの返事：{replied}/{len(beats)}', f'- ズレと外れの計算：{source}']
    if roles:
        out.append(f"- 仕掛けの向き：{roles.get('operator', 'operator')}→{roles.get('mark', 'mark')}")
    out.append('')
    if pairs:
        out += ['## ズレの推移(思い込み − 実際)', '',
                '| 番号 | ' + ' | '.join(p.get('label', p['id']) for p in pairs) + ' |',
                '|' + '---|' * (len(pairs) + 1)]
        for row in rows:
            out.append(f"| {row['id']} | " + ' | '.join(f"{row['gaps'][p['id']]:+d}" for p in pairs) + ' |')
        out.append('')
    missed = [row for row in rows if row['misses']]
    if missed:
        out += ['## 期待と外れた介入', '']
        out += [f"- {row['id']}：" + '、'.join(name(k) for k in row['misses']) for row in missed]
        out.append('')
    out += ['## 番号ごと', '']
    for beat, row in zip(beats, rows):
        head = f"### {beat['id']} {KINDS[beat['kind']]}"
        if beat.get('choice'):
            head += '：' + act(beat['choice']['action'])
        out += [head, '']
        if operations_at(data, beat):
            out.append('- 仕掛け：' + ops(operations_at(data, beat)))
        if beat.get('also'):
            out.append('- ほかの手：' + '、'.join(act(a) for a in beat['also']))
        if beat.get('rules'):
            out.append('- 規則：' + '、'.join(f"{r} {rules.get(str(r), {}).get('name', '')}" for r in beat['rules']))
        if beat.get('expected'):
            basis = '(暗示)' if beat.get('expected_basis') == 'implied' else ''
            where = f"(結果は{beat['result_in']}番)" if 'result_in' in beat else ''
            out.append(f"- 期待{basis}{where}：{listing(beat['expected'])}")
        out.append(f"- 実際：{listing(beat.get('actual', {}))}")
        if _generated(beat):
            reply = beat['generated']
            by = f"({reply['by']})" if 'by' in reply else ''
            out.append(f"- AIの返事{by}：{listing(reply['actual'])}")
            if 'words' in reply:
                out.append(f"- 拾った言葉：「{reply['words']}」")
        if row['misses']:
            out.append('- 外れ：' + '、'.join(name(k) for k in row['misses']))
        if row['clamped']:
            out.append('- 範囲外で丸めた：' + '、'.join(name(k) for k in row['clamped']))
        for reading in beat.get('readings', []):
            quote = f"「{reading['evidence']}」" if 'evidence' in reading else ''
            out.append(f"- 読み：{who(reading['by'])}→{name(reading['of'])} {JUDGMENTS[reading['judgment']]}{quote}")
        if beat.get('key_line'):
            out.append(f"- 鍵ゼリフ：「{beat['key_line']}」")
        if beat.get('delegation'):
            text = f"「{beat['delegation']['text']}」" if 'text' in beat['delegation'] else ''
            out.append(f"- {DELEGATIONS[beat['delegation']['type']]}{('：' + text) if text else ''}")
        if beat.get('device'):
            out.append(f"- 仕掛けの型：{beat['device']}")
        if beat.get('landing'):
            out.append(f"- 着地：{beat['landing']}")
        if beat.get('notes'):
            out.append(f"- メモ：{beat['notes']}")
        if beat.get('evidence'):
            out.append('- 根拠：' + ' '.join(f'「{q}」' for q in beat['evidence']))
        out.append('')
    return '\n'.join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description='Validate, replay, split and export hand-coded beats')
    p.add_argument('data', type=Path)
    p.add_argument('--evidence', type=Path, help='private evidence file to attach (keep it out of the repository)')
    p.add_argument('--source', type=Path, help='outline text to match quotes against (not stored)')
    p.add_argument('--generated', action='store_true',
                   help="use the AI's coded replies instead of the coded actual changes where filled in")
    p.add_argument('--case', help='export the SIE case for the state just before this beat')
    p.add_argument('--split', nargs=2, type=Path, metavar=('PUBLIC', 'PRIVATE'),
                   help='write the dataset without source text, and the text, to two new files')
    p.add_argument('-o', '--output', type=Path)
    args = p.parse_args(argv)
    inputs = {path.resolve() for path in (args.data, args.evidence, args.source) if path}
    outputs = [path.resolve() for path in ([args.output] if args.output else []) + (args.split or [])]
    if set(outputs) & inputs or len(set(outputs)) != len(outputs):
        p.error('outputs must differ from the inputs and from each other')
    data = json.loads(args.data.read_text(encoding='utf-8-sig'))
    source = args.source.read_text(encoding='utf-8-sig') if args.source else None
    if args.evidence:
        try:
            data = attach(data, json.loads(args.evidence.read_text(encoding='utf-8-sig')))
        except ValueError as error:
            print(error, file=sys.stderr)
            return 2
    problems = validate(data, source, require_evidence=bool(args.evidence))
    if problems:
        for line in problems:
            print(line, file=sys.stderr)
        return 2
    if args.split:
        if args.split[1].exists() and not text_fields(data):
            print(f'{args.split[1]}: the dataset has no source text, so the existing file '
                  'would be emptied (pass --evidence to keep its quotes)', file=sys.stderr)
            return 2
        public, private = split(data)
        for path, part in zip(args.split, (public, private)):
            path.write_text(json.dumps(part, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return 0
    if args.case is not None:
        try:
            text = json.dumps(to_case(data, args.case, args.generated), ensure_ascii=False, indent=2) + '\n'
        except ValueError as error:
            print(error, file=sys.stderr)
            return 2
    else:
        text = report(data, source is not None, args.generated) + '\n'
    if args.output:
        args.output.write_text(text, encoding='utf-8')
    else:
        sys.stdout.write(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())

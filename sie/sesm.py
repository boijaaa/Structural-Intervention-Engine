"""Personalized exploration over the SIE simulator. Standard library only."""
import argparse
import json
from pathlib import Path
from .cli import load_case
from .core import HoleError, check, distance
from .flip import Flip, FlipError
from .reply import Asker, OtherRun, open_holes, settle


def pattern(before, result):
    """Directed, signed changes. Ignore action labels and step size."""
    return changes_between(before, result.prediction.state)


def changes_between(before, after):
    signs = {}
    for key, value in after.values.items():
        delta = value - before.values[key]
        if abs(delta) > 1e-9:
            signs[key] = '+' if delta > 0 else '-'
    parts = {('change', k, v) for k, v in signs.items()}
    for edge in after.edges:
        if edge.source in signs and edge.target in signs and edge.weight:
            parts.add(('cochange', edge.source, edge.target, '+' if edge.weight > 0 else '-'))
    def links(state):
        return {(e.source, e.target): float(e.weight) for e in state.edges}
    old, new = links(before), links(after)
    for pair in old.keys() | new.keys():
        if old.get(pair) != new.get(pair):
            parts.add(('edge', *pair, str(new.get(pair))))
    for key in before.values:
        if before.frame.get(key, 1) != after.frame.get(key, 1):
            parts.add(('frame', key, str(after.frame.get(key, 1))))
        known, left = before.uncertainty.get(key, 0), after.uncertainty.get(key, 0)
        if known != left:
            parts.add(('observe' if left < known else 'blank', key))
    return parts


def novelty(parts, memory):
    if not parts:
        return 0.
    return 1 - max((len(parts & p) / len(parts | p) for p in memory), default=0.)


class Guard:
    """Fear lowers moves that bring a reaction back. Nothing is removed."""
    def __init__(self, data=None):
        data = data or {}
        self.threat = check(data.get('threat', 0.))
        self.habit = check(data.get('habit', 0.))
        # Reaction level per variable, for automatic +/- candidates.
        self.echo = {k: check(v) for k, v in data.get('echo', {}).items()}

    def penalty(self, action):
        echo = max([action.echo] + [self.echo.get(k, 0.) for k in action.deltas])
        return self.threat * self.habit * echo


class Learner:
    """Normalized LMS learns corrections to the fixed simulator score."""
    def __init__(self):
        self.weights = {}
        self.count = 0

    def predict(self, base, x):
        return base + sum(v * self.weights.get(k, 0.) for k, v in x.items())

    def fit_one(self, base, x, rating):
        if rating not in range(1, 6):
            raise ValueError("rating must be 1..5")
        error = (rating - 3) / 2 - self.predict(base, x)
        step = .5 * error / (1 + sum(v*v for v in x.values()))
        for k, v in x.items():
            self.weights[k] = self.weights.get(k, 0.) + step*v
        self.count += 1


def run(data, budget=12, threshold=.15, patience=2, feedback=None, learner=None,
        reply=None):
    if budget < 0 or patience < 1 or not -1 <= threshold <= 1:
        raise ValueError("invalid exploration settings")
    learner = learner or Learner()
    engine, actions = load_case(data)
    guard = Guard(data.get('guard'))
    if not set(guard.echo) <= set(engine.state.values):
        raise ValueError('Unknown guard variable')
    holes = data.get('holes', [])
    engine.check_holes(holes)
    flip = Flip(engine, data.get('flips', []), data.get('pairs', []))
    memory, trace = [], []
    low = 0
    reason = 'budget_exhausted'
    for _ in range(budget):
        moves, held = engine.with_holes(actions + engine.candidates() + flip.moves(engine.state.values), holes)
        ranked, rejected = engine.rank(moves)
        rejected += held
        if not ranked:
            reason = 'no_feasible_candidate'
            break
        options = []
        for e in ranked:
            parts = pattern(engine.state, e)
            n = novelty(parts, memory)
            x = dict(e.metrics, structural=n)
            ops = [op for op in ('connect', 'disconnect', 'deltas', 'reframe', 'observe', 'blank')
                   if getattr(e.action, op)]
            x['op:' + '+'.join(ops)] = 1.  # one feature per combination
            fear = guard.penalty(e.action)
            base = e.score + .4*n - .25*(1-n) - fear + flip.bonus(e.action)
            # Learned taste is capped and scaled by novelty, so a liked
            # operation cannot win again once its pattern has been seen.
            taste = max(-.3, min(.3, learner.predict(0., x)))
            options.append((base + n*taste, e, parts, x, base, fear))
        options.sort(key=lambda row: -row[0])
        # Ratings reorder candidates; stopping uses the unlearned base, so
        # a run of low ratings cannot make exploration end earlier.
        low = low + 1 if max(r[4] for r in options) < threshold else 0
        # In the grace period only a structurally new change is worth
        # executing. If none is left, hold this step without executing.
        # Nor is a move forced through when fear alone outweighs the threshold.
        fresh = [r for r in options if r[3]['structural'] > 0
                 and (not r[5] or r[5] < threshold)] if low else options
        score, e, parts, x, base, fear = (fresh or options)[0]
        row = dict(action=e.action.name, score=score, base=base, fear=fear, features=x,
                   candidates=[(r[1].action.name, r[0]) for r in options],
                   lowered=[(r[1].action.name, r[5]) for r in options if r[5]],
                   rejected=rejected, low_streak=low, executed=False)
        trace.append(row)
        if low >= patience:
            reason = 'exploration_saturated'
            break
        if not fresh:
            row['held'] = 'no structurally new candidate in the grace period'
            continue
        old = engine.state
        after, answered = e.prediction.state, {}
        if reply:
            answer = reply(dict(action=e.action.name, before=old.values, predicted=after.values,
                                holes=open_holes(after), flip=e.action.flip))
            if answer == 'q':
                row['held'] = 'stopped before a reply'
                reason = 'user_stop'
                break
            after, answered = settle(old, after, answer, engine.model.locked)
        engine.state = after
        engine.history.append(engine.state)
        engine.counts[engine.signature(e.action)] += 1
        movement = distance(old, engine.state)
        memory.append(parts)
        if answered.get('reply'):
            # Both the change that was tried and the one that came back are
            # now familiar; without the first, an ignored move would repeat.
            parts = changes_between(old, engine.state)
            memory.append(parts)
        row.update(executed=True, pattern=sorted(parts), before=old.values,
                   after=engine.state.values, movement=movement, rating=None, **answered)
        if holes:
            row['open_holes'] = open_holes(engine.state)
        if flip:
            row['flip'] = e.action.flip or None
            flip.done(e.action, engine.state.values)
            row['stored'] = flip.stored(engine.state.values)
        if feedback:
            rating = feedback(row)
            if rating == 'q':
                reason = 'user_stop'
                break
            if rating is not None:
                learner.fit_one(base, x, rating)
                row['rating'] = rating
    return dict(stop_reason=reason, steps=sum(t['executed'] for t in trace), trace=trace,
                ratings_seen=learner.count, weights=learner.weights.copy())


def _ends_without_newline(path):
    """True when the file has content whose last character is not a line break."""
    if not path.exists() or path.stat().st_size == 0:
        return False
    with path.open('rb') as f:
        f.seek(-1, 2)
        return f.read(1) not in (b'\n', b'\r')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('case', nargs='?', type=Path, default=Path('examples/explore.json'))
    p.add_argument('--rate', action='store_true')
    p.add_argument('--log', type=Path, default=Path('ratings.jsonl'))
    p.add_argument('--reply', action='store_true', help='ask what the partner actually changed after every move')
    p.add_argument('--reply-log', type=Path, default=Path('replies.jsonl'))
    p.add_argument('--blank', nargs='+', metavar='VAR', help='variables a move may leave unsaid (adds to "holes" in the case)')
    p.add_argument('--flip', nargs='+', metavar='VAR', help='variables that may suddenly be turned around once enough has built up (adds to "flips")')
    p.add_argument('--budget', type=int, default=12)
    p.add_argument('--threshold', type=float, default=.15)
    p.add_argument('--patience', type=int, default=2)
    p.add_argument('--output', type=Path, default=Path('trace.json'))
    args = p.parse_args()
    if args.output.resolve() in {args.case.resolve(), args.log.resolve()} or args.log.resolve() == args.case.resolve():
        p.error("case, log and output must be different files")
    if args.reply and args.rate:
        p.error("--reply and --rate cannot be used together")
    if args.reply and args.reply_log.resolve() in {args.case.resolve(), args.log.resolve(), args.output.resolve()}:
        p.error("--reply-log must differ from the other files")
    # Create the folders first, so a long rating session is not lost at the end.
    for path in [args.output] + ([args.log] if args.rate else []):
        path.parent.mkdir(parents=True, exist_ok=True)
    learner = Learner()
    if args.log.exists():
        decoder = json.JSONDecoder()
        # Read records one after another instead of line by line: old logs may
        # hold two on one line, and splitlines() also cuts at characters such
        # as U+2028 that are legal inside a JSON string.
        text = args.log.read_text(encoding='utf-8-sig').strip()
        pos = 0
        while pos < len(text):
            item, pos = decoder.raw_decode(text, pos)
            learner.fit_one(item['base'], item['features'], item['rating'])
            while pos < len(text) and text[pos].isspace():
                pos += 1

    def ask(row):
        print(row['action'], row['before'], '→', row['after'])
        while True:
            try:
                answer = input('発見の面白さ 1〜5 / Enterで保留 / qで終了 > ').strip()
            except (EOFError, KeyboardInterrupt):
                # Input ended (Ctrl+Z / Ctrl+D) or Ctrl+C: stop like 'q' so
                # the trace is still written and earlier ratings stay logged.
                print()
                return 'q'
            if answer in ('', 'q'):
                return answer or None
            if answer in ['1','2','3','4','5']:
                # A log edited by hand may have lost its last newline; start a
                # new line so this record is not glued onto the previous one.
                newline_first = _ends_without_newline(args.log)
                with args.log.open('a', encoding='utf8') as f:
                    if newline_first:
                        f.write('\n')
                    print(json.dumps(dict(row, rating=int(answer)), ensure_ascii=False), file=f)
                return int(answer)

    data = json.loads(args.case.read_text(encoding='utf-8-sig'))
    if args.blank:
        data['holes'] = list(dict.fromkeys(data.get('holes', []) + args.blank))
    if args.flip:
        data['flips'] = list(dict.fromkeys(data.get('flips', []) + args.flip))
    asker = Asker(args.reply_log, locked=data.get('model', {}).get('locked', [])) if args.reply else None
    try:
        result = run(data, args.budget, args.threshold, args.patience, ask if args.rate else None,
                     learner, asker)
    except (OtherRun, HoleError, FlipError) as error:
        p.error(str(error))
    for r in result['trace']:
        print('実行' if r['executed'] else '保留', r['action'],
              '新規性', round(r['features']['structural'], 3), '予測値', round(r['score'], 3),
              *(['埋まった', *r['filled']] if r.get('filled') else []))
    print(result['stop_reason'], '学習件数', learner.count)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')


if __name__ == '__main__':
    main()

"""配役替え:同じ一手を、一つだけ変えた版で打ち比べて、そこにしか出ない変化を拾う。

    python -m sie.recast examples/domain_transfer.json --move accelerate
    python -m sie.recast examples/operator_and_mark.json --beat 30 --move a.warm \\
        --reply --say 主語なし 私が 私たちが 英語

どの版も同じ状態から始まり、違うのは一か所だけ。

  伏せる --blank  その変数のことは言わない
  切る   --cut    矢印を1本なくしてから打つ
  替える --cast   同じことを別の人物にする(a.x を動かす手 → b.x を動かす手)
  言い方 --say    中身は同じで、投げる言葉だけ変える

平均はとらない。少ない版にしか出なかった変化ほど上に並べる。
伏せる・言い方は、SIEの計算だけでは差が出ない(相手が読んで初めて変わる)ので、
--reply で版ごとの返事を入れて使う。
"""
import argparse
import json
from dataclasses import replace
from pathlib import Path

from .cli import load_case
from .core import Explorer, HoleError
from .cyclic import agent_of
from .reply import EPS, NOTICE, Asker, OtherRun, open_holes, settle

ASIS = 'そのまま'


def _with_state(engine, state):
    other = Explorer(engine.model, engine.weights)
    other.state = state
    return other


def versions(engine, action, holes=(), cuts=(), cast=False, say=(), agents=None):
    """(版の名前, engine, action) の一覧。打てない版は入れない。"""
    engine.check_holes(holes)
    values, model = engine.state.values, engine.model
    edges = {(e.source, e.target): e for e in engine.state.edges}
    for pair in cuts:
        if pair not in edges:
            raise ValueError(f'ない矢印は切れません: {",".join(pair)}')
    said = set(action.deltas) | set(action.observe) | set(action.blank)
    out = [(f'伏せる {h}', engine, replace(action, blank={**action.blank, h: 1.}))
           for h in holes if h not in said]
    touched = set(action.disconnect) | {(e.source, e.target) for e in action.connect}
    out += [(f'切る {s}→{t}',
             _with_state(engine, replace(engine.state, edges=tuple(e for p, e in edges.items() if p != (s, t)))),
             action)
            for s, t in cuts if (s, t) not in touched]
    if cast and action.deltas:
        everyone = sorted({agent_of(k, agents) for k in values})
        for old in sorted({agent_of(k, agents) for k in action.deltas}):
            for new in everyone:
                moved = {k: f'{new}.{k.split(".", 1)[1]}' if agent_of(k, agents) == old and '.' in k else k
                         for k in action.deltas}
                ok = new != old and set(moved.values()) <= set(values) and len(set(moved.values())) == len(moved)
                if ok and not set(moved.values()) & model.locked:
                    # 替えた先を直接動かせるかは問わない。打ち比べるための仮の手なので
                    free = Explorer(replace(model, manipulable=()), engine.weights)
                    free.state = engine.state
                    out.append((f'替える {old}→{new}', free,
                                replace(action, deltas={moved[k]: d for k, d in action.deltas.items()})))
    out += [(f'言い方 {name}', engine, action) for name in dict.fromkeys(say)]
    # 言い方だけを比べるときは、「そのまま」も結局どれかの言い方なので入れない
    only_wording = bool(say) and len(out) == len(set(say))
    return out if only_wording else [(ASIS, engine, action)] + out


def moved(before, after, least):
    return {k: '+' if after[k] > v else '-' for k, v in before.items() if abs(after[k] - v) >= least}


def compare(results):
    """results: {版: {変数: '+'/'-'}} → 変化ごとの、出た版。少ない順。"""
    seen = {}
    for name, changes in results.items():
        for change in changes.items():
            seen.setdefault(change, []).append(name)
    return [dict(variable=k, direction=d, versions=names)
            for (k, d), names in sorted(seen.items(), key=lambda item: (len(item[1]), item[0]))]


def run(engine, action, reply=None, **changes):
    """全部の版で同じ一手を打つ。reply があれば版ごとに相手の返事を聞く。

    返事のなかった版は、予測と返事が混ざらないように比べる相手から外す。"""
    rows, stopped = [], False
    for name, world, act in versions(engine, action, **changes):
        before, predicted = world.state, world.predict(act).state
        after, answered = predicted, {}
        if reply:
            answer = reply(dict(action=f'{act.name} [{name}]', before=before.values,
                                predicted=predicted.values, holes=open_holes(predicted)))
            if answer == 'q':
                stopped = True
                break
            after, answered = settle(before, predicted, answer, world.model.locked)
        counted = not reply or answered['reply'] is not None
        least = EPS if reply else NOTICE - EPS
        rows.append(dict(version=name, counted=counted, after=after.values, **answered,
                         changes=moved(before.values, after.values, least) if counted else {}))
    changes = compare({r['version']: r['changes'] for r in rows if r['counted']})
    total = sum(r['counted'] for r in rows)
    for r in rows:
        r['only_here'] = [c['variable'] + c['direction'] for c in changes
                          if total > 1 and c['versions'] == [r['version']]]
        # ほか全部に出て、ここだけ出なかった変化。2版だと only_here の裏返しなので出さない
        r['only_missing'] = [c['variable'] + c['direction'] for c in changes
                             if r['counted'] and total > 2 and len(c['versions']) == total - 1
                             and r['version'] not in c['versions']]
    return dict(move=action.name, compared=total, stopped=stopped, versions=rows, changes=changes)


def show(result, out=print):
    out(f"手: {result['move']} / 比べた版: {result['compared']}")
    same = []
    for r in result['versions']:
        if not r['counted']:
            out(f"■ {r['version']}: 返事なし(比べていない)")
            continue
        notes = [f'{label} {" ".join(r[key])}' for label, key in
                 (('ここだけ', 'only_here'), ('ここだけ出ない', 'only_missing')) if r[key]]
        if r.get('filled'):
            notes.append(f"埋まった {' '.join(r['filled'])}")
        words = (r.get('reply') or {}).get('words')
        if words:
            notes.append(f'「{words}」')
        if notes:
            out(f"■ {r['version']}: " + ' / '.join(notes))
        else:
            same.append(r['version'])
    if same:
        out('とくに違いのない版: ' + '、'.join(same))
    shared = [f"{c['variable']}{c['direction']}({len(c['versions'])})" for c in result['changes']
              if len(c['versions']) > 1]
    if shared:
        out('複数の版に出た変化: ' + ' '.join(shared))


def main(argv=None):
    p = argparse.ArgumentParser(description='同じ一手を、一つだけ変えた版で打ち比べる')
    p.add_argument('case', type=Path, help='SIEのケースJSON、または --beat つきの sie-beats データ')
    p.add_argument('--beat', help='sie-beats データの、この番号の直前から')
    p.add_argument('--move', help='打つ手の名前。省くと、いちばん点の高い手')
    p.add_argument('--blank', nargs='+', default=[], metavar='VAR', help='伏せる変数')
    p.add_argument('--cut', nargs='*', metavar='元,先', help='切る矢印。何も書かなければ全部')
    p.add_argument('--cast', action='store_true', help='同じことを別の人物にする')
    p.add_argument('--say', nargs='+', default=[], metavar='言い方', help='投げる言葉だけ変えた版(--reply のとき)')
    p.add_argument('--reply', action='store_true', help='版ごとに、相手の返事で動いたものを聞く')
    p.add_argument('--reply-log', type=Path, default=Path('replies-recast.jsonl'))
    p.add_argument('--output', type=Path, default=Path('recast_trace.json'))
    a = p.parse_args(argv)
    paths = [x.resolve() for x in (a.case, a.output, a.reply_log)]
    if len(set(paths)) != 3:
        p.error('ケース、出力、返事の記録は別のファイルにしてください')
    if a.say and not a.reply:
        p.error('--say は --reply と一緒に使います(言い方だけでは、SIEの計算は変わりません)')
    data = json.loads(a.case.read_text(encoding='utf-8-sig'))
    scale = agents = None
    if data.get('format', '').startswith('sie-beats'):
        if not a.beat:
            p.error('sie-beats のデータには --beat が要ります')
        from .beats import to_case
        scale = {k: v.get('max', 10) for k, v in data['variables'].items()}
        agents = {k: v.get('agent', agent_of(k)) for k, v in data['variables'].items()}
        try:
            data = to_case(data, a.beat)
        except ValueError as error:
            p.error(str(error))
    engine, actions = load_case(data)
    moves = {m.name: m for m in actions + engine.candidates()}
    if a.move and a.move not in moves:
        p.error(f'その手はありません: {a.move}(使えるのは {" ".join(moves)})')
    if a.move:
        action = moves[a.move]
    else:
        ranked, _ = engine.rank(list(moves.values()))
        if not ranked:
            p.error('打てる手がありません')
        action = ranked[0].action
    holes = list(dict.fromkeys(data.get('holes', []) + a.blank))
    chosen = bool(holes or a.cut is not None or a.cast or a.say)
    if a.reply and not chosen:
        p.error('どこを変えるか選んでください(--blank / --cut / --cast / --say)')
    every = [(e.source, e.target) for e in engine.state.edges]
    if a.cut is None:
        cuts = [] if chosen else every
    else:
        cuts = [tuple(x.split(',', 1)) for x in a.cut] or every
    asker = Asker(a.reply_log, scale, engine.model.locked, carry=False, unit='版目') if a.reply else None
    try:
        result = run(engine, action, asker, holes=holes, cuts=cuts, cast=a.cast or not chosen,
                     say=a.say, agents=agents)
    except (OtherRun, HoleError, ValueError) as error:
        p.error(str(error))
    show(result)
    names = [r['version'] for r in result['versions']]
    if a.cast and not any(n.startswith('替える') for n in names):
        print('替えられる人物はいませんでした(同じ名前の変数を持つ人物がいるときだけ替えられます)')
    if holes and not a.reply:
        print('伏せる版は、--reply で相手の返事を入れないと差が出ません')
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()

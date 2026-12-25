"""Deterministic, domain-independent intervention and exploration prototype."""
from dataclasses import dataclass, field, replace
from collections import Counter
from math import isfinite
from typing import Mapping

HOLE = .5  # uncertainty from which a variable counts as an open hole

def unit(x):
    return min(1.0, max(0.0, x))

def check(x, lo=0., hi=1.):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x) or not lo <= x <= hi:
        raise ValueError(f"Expected value in [{lo}, {hi}]: {x}")
    return float(x)

def signed(d):
    """Two decimals when that is exact, otherwise every digit."""
    short = f"{d:+.2f}"
    return short if float(short) == d else f"{d:+}"

class HoleError(ValueError):
    """A variable that cannot be left unsaid."""

@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    weight: float
    def __post_init__(self):
        check(self.weight, -1, 1)

@dataclass(frozen=True)
class Action:
    name: str
    deltas: Mapping[str, float] = field(default_factory=dict)
    connect: tuple[Edge, ...] = ()
    disconnect: tuple[tuple[str, str], ...] = ()
    reframe: Mapping[str, float] = field(default_factory=dict)
    cost: float = 0.1
    # Exogenous expected uncertainty reduction; not inferred.
    observe: Mapping[str, float] = field(default_factory=dict)
    # How likely someone reacts to this move (0 = nobody, 1 = surely).
    echo: float = 0.
    # Left unsaid: raises uncertainty, the opposite of observe. The partner
    # has to fill the hole; nothing in the simulator fills it.
    blank: Mapping[str, float] = field(default_factory=dict)
    # Name of the variable this move suddenly turns around (see sie.flip).
    flip: str = ''
    def __post_init__(self):
        check(self.echo)

@dataclass(frozen=True)
class State:
    values: Mapping[str, float]
    edges: tuple[Edge, ...] = ()
    uncertainty: Mapping[str, float] = field(default_factory=dict)
    frame: Mapping[str, float] = field(default_factory=dict)

@dataclass(frozen=True)
class Model:
    initial: State
    locked: frozenset[str] = frozenset()
    protected: Mapping[str, float] = field(default_factory=dict)
    manipulable: tuple[str, ...] = ()
    damping: float = .65
    horizon: int = 5

    def __post_init__(self):
        names = set(self.initial.values)
        if not names:
            raise ValueError("At least one variable required")
        for value in self.initial.values.values():
            check(value)
        for mapping in (self.initial.uncertainty, self.initial.frame, self.protected):
            for value in mapping.values():
                check(value)
        if not (self.locked | set(self.protected) | set(self.manipulable) | set(self.initial.uncertainty) | set(self.initial.frame)) <= names:
            raise ValueError("Unknown variable")
        if not 0 < self.damping < 1 or not isinstance(self.horizon, int) or not 1 <= self.horizon <= 100:
            raise ValueError("Invalid propagation settings")
        pairs = set()
        for e in self.initial.edges:
            if not {e.source, e.target} <= names or (e.source, e.target) in pairs:
                raise ValueError("Invalid or duplicate edge")
            pairs.add((e.source, e.target))

@dataclass(frozen=True)
class Weights:
    novelty: float = .25
    information: float = .15
    propagation: float = .25
    fidelity: float = .25
    cost: float = .10
    repetition: float = .20
    opening: float = .15
    def __post_init__(self):
        for v in vars(self).values():
            check(v)
        if sum(v for k, v in vars(self).items() if k != 'opening') == 0:
            raise ValueError("All weights are zero")

@dataclass(frozen=True)
class Prediction:
    state: State
    trajectory: tuple[dict[str, float], ...]
    affected: tuple[str, ...]

@dataclass(frozen=True)
class Evaluation:
    action: Action
    prediction: Prediction
    metrics: dict[str, float]
    score: float

def distance(a: State, b: State):
    """Normalized distance including numeric state, topology and frame."""
    names = set(a.values)
    if names != set(b.values):
        raise ValueError("Incompatible states")
    dv = sum(abs(a.values[n]-b.values[n]) for n in names)/len(names)
    df = sum(abs(a.frame.get(n,1)-b.frame.get(n,1)) for n in names)/len(names)
    du = sum(abs(a.uncertainty.get(n,0)-b.uncertainty.get(n,0)) for n in names)/len(names)
    ea = {(e.source,e.target):e.weight for e in a.edges}
    eb = {(e.source,e.target):e.weight for e in b.edges}
    keys = ea.keys() | eb.keys()
    de = sum(abs(ea.get(k,0)-eb.get(k,0))/2 for k in keys)/max(1,len(keys))
    return .55*dv + .15*df + .15*de + .15*du

class Explorer:
    def __init__(self, model: Model, weights: Weights = Weights()):
        self.model = model
        self.weights = weights
        self.state = model.initial
        self.history = [self.state]
        self.counts = Counter()
        self.trace = []

    def predict(self, action: Action) -> Prediction:
        m, s = self.model, self.state
        names = set(s.values)
        check(action.cost)
        if not (set(action.deltas)|set(action.reframe)|set(action.observe)|set(action.blank)) <= names:
            raise ValueError("Unknown action variable")
        if set(action.deltas) & m.locked:
            raise ValueError("Direct intervention on locked variable")
        if set(action.blank) & m.locked:
            raise ValueError("A locked variable cannot be a hole: nobody could fill it")
        if m.manipulable and not set(action.deltas) <= set(m.manipulable):
            raise ValueError("Variable is not directly manipulable")
        edges = {(e.source,e.target):e for e in s.edges}
        for pair in action.disconnect:
            if pair not in edges:
                raise ValueError("Cannot remove an absent edge")
            del edges[pair]
        for e in action.connect:
            if not {e.source,e.target} <= names:
                raise ValueError("Unknown edge endpoint")
            edges[e.source,e.target] = e
        frame = dict(s.frame)
        uncertainty = dict(s.uncertainty)
        for k,v in action.reframe.items():
            frame[k] = check(v)
        for k,v in action.observe.items():
            uncertainty[k] = max(0., uncertainty.get(k,0)-check(v))
        for k,v in action.blank.items():
            uncertainty[k] = unit(uncertainty.get(k,0)+check(v))
        values = dict(s.values)
        for k,v in action.deltas.items():
            values[k] = unit(values[k]+check(v,-1,1))
        pulse = {k:values[k]-s.values[k] for k in names}
        trajectory = [dict(values)]
        affected = {k for k,v in pulse.items() if abs(v)>1e-9}
        # Each round propagates only the previous realized change; feedback
        # is possible but finite; locked variables are clamped every round.
        for _ in range(m.horizon):
            incoming = {k:0. for k in names}
            for e in edges.values():
                incoming[e.target] += pulse[e.source]*e.weight*m.damping
            new = {k:values[k] if k in m.locked else unit(values[k]+incoming[k]) for k in values}
            pulse = {k:new[k]-values[k] for k in names}
            affected.update(k for k,v in pulse.items() if abs(v)>1e-9)
            values = new
            trajectory.append(dict(values))
            if max(map(abs,pulse.values())) < 1e-9:
                break
        return Prediction(State(values,tuple(edges.values()),uncertainty,frame),tuple(trajectory),tuple(sorted(affected)))

    def evaluate(self, action: Action) -> Evaluation:
        prediction = self.predict(action)
        s, p = self.state, prediction.state
        novelty = min(distance(p,h) for h in self.history)
        learned = {k: s.uncertainty.get(k,0)-p.uncertainty.get(k,0) for k in s.values}
        information = sum(max(0., d) for d in learned.values())/len(s.values)
        impact = sum(max(abs(t[k]-s.values[k]) for t in prediction.trajectory) for k in s.values)/len(s.values)
        protection = self.model.protected
        fidelity = 1-sum(w*abs(p.values[k]-self.model.initial.values[k]) for k,w in protection.items())/max(1,sum(protection.values()))
        key = self.signature(action)
        repetition = self.counts[key]/(1+self.counts[key])
        # Frame changes affect evaluation, rather than silently changing physical state.
        relevance = sum(s.frame.get(k,1)*abs(p.values[k]-s.values[k]) for k in s.values)/len(s.values)
        propagation = (impact + relevance)/2
        metrics = dict(novelty=novelty, information=information, propagation=propagation,
                       fidelity=fidelity, cost=action.cost, repetition=repetition)
        w = self.weights
        opening = 0.
        if action.blank:
            # A hole is worth as much as the story would move if it were filled.
            opening = sum(-d*self.reach(k) for k,d in learned.items() if d < 0)
            metrics['opening'] = opening
        # Fidelity is a penalty relative to perfect preservation, so no-op
        # candidates do not get an automatic positive reward.
        score = w.novelty*novelty+w.information*information+w.propagation*propagation-w.fidelity*(1-fidelity)-w.cost*action.cost-w.repetition*repetition
        if action.blank:
            score += w.opening*opening
        return Evaluation(action,prediction,metrics,score)

    @staticmethod
    def signature(a):
        return (tuple(sorted(a.deltas.items())), tuple(sorted((e.source,e.target,e.weight) for e in a.connect)), tuple(sorted(a.disconnect)), tuple(sorted(a.reframe.items())),tuple(sorted(a.observe.items())),tuple(sorted(a.blank.items())))

    def reach(self, name, push=.25):
        """How far filling this variable would ripple: mean peak change of all
        variables per unit of push, averaged over both directions."""
        values, total, sides = self.state.values, 0., 0
        free = replace(self.model, manipulable=())
        probe = Explorer(free, self.weights)
        probe.state = self.state
        for d in (-push, push):
            moved = abs(unit(values[name]+d)-values[name])
            if moved < 1e-9:
                continue
            path = probe.predict(Action(name, {name: d})).trajectory
            total += sum(max(abs(t[k]-values[k]) for t in path) for k in values)/len(values)/moved
            sides += 1
        return total/sides if sides else 0.

    def with_holes(self, actions, holes):
        """Moves to consider when some variables may be left unsaid.

        Every move also gets a version with one hole. Until the partner fills
        an open hole, moves that would state it are held back. Returns the
        moves and the names of those held back."""
        is_open = {h for h in holes if self.state.uncertainty.get(h, 0) >= HOLE}
        def says(a):
            return set(a.deltas) | set(a.observe)
        free = [a for a in actions if not says(a) & is_open]
        held = [(a.name, "States an open hole") for a in actions if says(a) & is_open]
        return free + [replace(a, name=f"{a.name} ?{h}", blank={h: 1.})
                       for h in holes if h not in is_open
                       for a in free if h not in says(a) and not a.blank], held

    def check_holes(self, holes):
        for h in holes:
            if h not in self.state.values:
                raise HoleError(f"知らない変数は穴にできません: {h}")
            if h in self.model.locked:
                raise HoleError(f"固定された変数は穴にできません(相手が埋められないため): {h}")

    def candidates(self, step=.25):
        check(step,1e-8,1)
        return [Action(f"{k}:{signed(d)}",{k:d},cost=abs(d)*.2)
                for k in sorted(self.model.manipulable or tuple(self.state.values))
                if k not in self.model.locked
                for d in (-step,step) if abs(unit(self.state.values[k]+d)-self.state.values[k])>1e-9]

    def rank(self, actions):
        results, rejected = [], []
        for a in actions:
            try:
                e = self.evaluate(a)
                if distance(self.state,e.prediction.state) <= 1e-9:
                    rejected.append((a.name,"No state change"))
                else:
                    results.append(e)
            except ValueError as ex:
                rejected.append((a.name,str(ex)))
        return sorted(results,key=lambda e:(-e.score,e.action.name)), rejected

    def run(self, actions=(), *, budget=5, threshold=.001, step=.25, automatic=True):
        if not isinstance(budget,int) or budget<0 or not isfinite(threshold):
            raise ValueError("Invalid budget or threshold")
        actions = tuple(actions)
        reason = "budget_exhausted"
        for _ in range(budget):
            ranked, rejected = self.rank(list(actions)+(self.candidates(step) if automatic else []))
            if not ranked or ranked[0].score < threshold:
                reason = "no_feasible_candidate" if not ranked else "exploration_saturated"
                self.trace.append({"selected":None,"rejected":rejected,"ranked":[{"action":e.action.name,"score":e.score,"metrics":e.metrics} for e in ranked]})
                break
            e=ranked[0]
            self.state=e.prediction.state
            self.history.append(self.state)
            self.counts[self.signature(e.action)]+=1
            self.trace.append({"selected":e.action.name,"score":e.score,"metrics":e.metrics,"affected":e.prediction.affected,
                               "trajectory":e.prediction.trajectory,"state":dict(self.state.values),"frame":dict(self.state.frame),
                               "uncertainty":dict(self.state.uncertainty),"edges":[vars(edge) for edge in self.state.edges],
                               "ranked":[{"action":r.action.name,"score":r.score,"metrics":r.metrics} for r in ranked],"rejected":rejected})
        return {"stop_reason":reason,"steps":len(self.history)-1,"state":dict(self.state.values),"trace":list(self.trace)}

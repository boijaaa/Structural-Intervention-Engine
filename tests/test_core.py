import json
import unittest
from pathlib import Path
from sie import Action, Edge, Explorer, Model, State, Weights
from sie.cli import load_case

ROOT=Path(__file__).resolve().parents[1]

class EngineTests(unittest.TestCase):
    def case(self, name="feedback"):
        return load_case(json.loads((ROOT/"examples"/f"{name}.json").read_text()))
    def test_asymmetric_paths_converge(self):
        engine, actions=self.case()
        for a in actions[:2]:
            result=engine.predict(a)
            self.assertGreater(result.state.values["investigation"],0.3)
            self.assertGreater(result.state.values["workload"],0.2)
            self.assertEqual(result.state.values["commitment"],0.9)
        self.assertEqual(engine.state.values["investigation"],0.3)
    def test_chain_and_feedback(self):
        m=Model(State({"a":.2,"b":.2,"c":.2},(Edge("a","b",1),Edge("b","c",1),Edge("c","a",.5))),damping=.5,horizon=3)
        p=Explorer(m).predict(Action("pulse",{"a":.2}))
        self.assertAlmostEqual(p.state.values["b"],.3)
        self.assertAlmostEqual(p.state.values["c"],.25)
        self.assertAlmostEqual(p.state.values["a"],.4125)
    def test_locked_indirect(self):
        m=Model(State({"a":.2,"b":.2},(Edge("a","b",1),)),locked=frozenset({"b"}))
        e=Explorer(m)
        self.assertEqual(e.predict(Action("pulse",{"a":.5})).state.values["b"],.2)
        with self.assertRaises(ValueError):
            e.predict(Action("forbidden",{"b":.5}))
    def test_protection_penalty(self):
        m=Model(State({"a":.2,"b":.2}),protected={"a":1})
        e=Explorer(m)
        self.assertLess(e.evaluate(Action("a",{"a":.4})).score,e.evaluate(Action("b",{"b":.4})).score)
    def test_observation(self):
        e,actions=self.case()
        x=e.evaluate(actions[2])
        self.assertGreater(x.metrics["information"],0)
        self.assertAlmostEqual(x.prediction.state.uncertainty["investigation"],.3)
        self.assertEqual(x.prediction.state.values,e.state.values)
    def test_topology_and_frame(self):
        e,actions=self.case("domain_transfer")
        r=e.predict(actions[1])
        self.assertNotIn(("optimization_pressure","technical_debt"),[(x.source,x.target) for x in r.state.edges])
        p=e.predict(actions[2])
        self.assertIn(("local_efficiency","technical_debt"),[(x.source,x.target) for x in p.state.edges])
        e,actions=self.case()
        self.assertEqual(e.predict(actions[3]).state.frame["workload"],.2)
    def test_state_unchanged_by_ranking(self):
        e,actions=self.case()
        a=e.state
        ranked,_=e.rank(actions)
        self.assertTrue(ranked)
        self.assertIs(e.state,a)
        self.assertEqual(len(e.history),1)
    def test_stop_and_repetition(self):
        e,actions=self.case()
        self.assertEqual(e.run(actions,budget=2,threshold=2)["stop_reason"],"exploration_saturated")
        e,actions=self.case()
        r=e.run(actions,budget=1,automatic=False,threshold=-1)
        self.assertEqual(r["steps"],1)
        used=next(a for a in actions if a.name==r["trace"][0]["selected"])
        self.assertEqual(e.evaluate(used).metrics["repetition"],.5)
    def test_noop_and_invalid(self):
        e,actions=self.case()
        r,bad=e.rank([Action("invalid",{"unknown":.2}),Action("noop")])
        self.assertFalse(r)
        self.assertEqual(len(bad),2)
    def test_bounds(self):
        e,actions=self.case()
        x=e.predict(Action("large",{"positive_signal":1.0}))
        self.assertTrue(all(0<=v<=1 for t in x.trajectory for v in t.values()))
    def test_deterministic(self):
        e,a=self.case()
        f,b=self.case()
        self.assertEqual(e.run(a,budget=3),f.run(b,budget=3))

if __name__=="__main__":
    unittest.main()

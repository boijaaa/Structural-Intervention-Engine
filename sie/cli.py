import argparse
import json
from pathlib import Path
from .core import Action, Edge, Explorer, Model, State, Weights

def load_case(data):
    s=data["state"]
    state=State(s["values"],tuple(Edge(**e) for e in s.get("edges",[])),s.get("uncertainty",{}),s.get("frame",{}))
    m=data.get("model",{})
    model=Model(state,frozenset(m.get("locked",[])),m.get("protected",{}),tuple(m.get("manipulable",[])),m.get("damping",.65),m.get("horizon",5))
    actions=[]
    for a in data.get("actions",[]):
        actions.append(Action(a["name"],a.get("deltas",{}),tuple(Edge(**e) for e in a.get("connect",[])),tuple(tuple(e) for e in a.get("disconnect",[])),a.get("reframe",{}),a.get("cost",.1),a.get("observe",{}),a.get("echo",0.),a.get("blank",{})))
    return Explorer(model,Weights(**data.get("weights",{}))),actions

def main():
    p=argparse.ArgumentParser(description="Structural intervention engine")
    p.add_argument("case",type=Path)
    p.add_argument("--budget",type=int,default=5)
    p.add_argument("--threshold",type=float,default=.001)
    p.add_argument("--step",type=float,default=.25)
    p.add_argument("--manual-only",action="store_true")
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    if args.output and args.output.resolve()==args.case.resolve():
        p.error("case and output must be different files")
    engine,actions=load_case(json.loads(args.case.read_text(encoding="utf-8-sig")))
    result=engine.run(actions,budget=args.budget,threshold=args.threshold,step=args.step,automatic=not args.manual_only)
    output=json.dumps(result,ensure_ascii=False,indent=2)
    if args.output:
        args.output.write_text(output+"\n",encoding="utf-8")
    else:
        print(output)

if __name__=="__main__":
    main()

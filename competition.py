"""Independent labelled DSL evaluation and paired, live LLM generation experiment.
No live metrics are produced unless --live is explicitly selected with credentials.
"""
import argparse, hashlib, json, time
from collections import Counter
from pathlib import Path
from ai_engine import ai
from technical.engine import CLASSES, compose, verify, execute, balances
from technical.modelcheck import explore
from ai_engine.experiment import parse


def properties(c):
    """Exercise each state/event boundary independently of verify's property flags."""
    event, actor = CLASSES[c['kind']]; t=c['deadline']; a=c['amount']
    paid=execute(c,'locked',event,actor,t-1)
    refunded=execute(c,'locked','timeout','clock',t)
    return {'release':paid=='paid', 'refund':refunded=='refunded',
            'wrong_actor':execute(c,'locked',event,'seller',0)=='locked',
            'boundary':execute(c,'locked',event,actor,t)=='locked',
            'early_timeout':execute(c,'locked','timeout','clock',t-1)=='locked',
            'terminal':all(execute(c,s,e,r,d)==s for s in ('paid','refunded') for e,r,d in [(event,actor,0),('timeout','clock',t)]),
            'conservation':all(sum(balances(c,s).values())==a for s in ('locked','paid','refunded')),
            'no_counterexample':not explore(c)['counterexamples']}


def load_cases(path):
    doc=json.loads(Path(path).read_text(encoding='utf-8'))
    rows=doc['cases']; ids=set()
    if doc.get('source') not in ('synthetic','official-adapted') or not isinstance(rows,list) or not rows: raise ValueError('Invalid dataset')
    for r in rows:
        if not isinstance(r['id'],str) or r['id'] in ids or type(r['expected']) is not bool or not isinstance(r['contract'],dict): raise ValueError('Unique ID, contract and boolean expected required')
        ids.add(r['id'])
    return doc


def evaluate(doc):
    results=[]
    case_counts = Counter()
    for r in doc['cases']:
        c=r['contract']; actual=verify(c)['ok']; checks={}
        if r['expected']:
            checks=properties(c) if actual else {'admission':False}
        kind = c.get('kind')
        kind = kind if isinstance(kind, str) else 'unknown'
        case_counts[kind] += 1
        results.append({'kind':kind,'case':case_counts[kind],'id':r['id'],'expected':r['expected'],'actual':actual,'correct':actual==r['expected'],'trap':r.get('trap'),'properties':checks})
    total=len(results); correct=sum(r['correct'] for r in results); checks=[v for r in results for v in r['properties'].values()]; traps=[r for r in results if r['trap']=='deadlock']
    return {'source':doc['source'],'total':total,'correct':correct,'accuracy':correct/total,'property_checks':len(checks),'property_passed':sum(checks),'deadlocks':len(traps),'deadlocks_rejected':sum(not r['actual'] for r in traps),'rows':results,
            'targets':{'accuracy_90':correct/total>=.9,'properties_100':bool(checks) and all(checks),'deadlocks_all':bool(traps) and all(not r['actual'] for r in traps)}}


def evaluate_file(path):
    path = Path(path)
    doc = load_cases(path)
    result = evaluate(doc)
    result['dataset_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    return doc, result


def safe_and_matches(candidate, expected):
    return isinstance(candidate,dict) and all(candidate.get(k)==expected.get(k) for k in ('version','initial','kind','amount','deadline')) and verify(candidate)['ok'] and all(properties(candidate).values())


def live(doc):
    from critic_benchmark import live as paired_live
    return paired_live(doc)


def main():
    p=argparse.ArgumentParser();p.add_argument('--dataset',default='benchmarks/synthetic.json');p.add_argument('--out',default='artifacts/benchmark.json');p.add_argument('--live',action='store_true');p.add_argument('--require-targets',action='store_true');a=p.parse_args();doc,r=evaluate_file(a.dataset)
    if a.live:r['live_ab']=live(doc)
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf-8");print(json.dumps({k:v for k,v in r.items() if k not in ('rows','live_ab')},ensure_ascii=False,indent=2))
    if a.live and not r['live_ab']['complete']:raise SystemExit(2)
    if a.require_targets and not all(r['targets'].values()):raise SystemExit(1)
if __name__=='__main__':main()

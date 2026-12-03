"""Independent labelled DSL evaluation and paired, live LLM generation experiment.
No live metrics are produced unless --live is explicitly selected with credentials.
"""
import argparse, hashlib, json, time
from ai_engine.local_interview import screen_turn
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
    dispute = execute(c, 'locked', 'dispute_opened', 'buyer', 0)
    return {'dispute_freezes_payout': dispute == 'disputed' and execute(c,dispute,event,actor,t-1) == dispute,
            'dispute_refund': execute(c,dispute,'timeout','clock',t) == 'refunded' and balances(c,dispute)['escrow'] == a,
            'release':paid=='paid', 'refund':refunded=='refunded',
            'wrong_actor':execute(c,'locked',event,'seller',0)=='locked',
            'boundary':execute(c,'locked',event,actor,t)=='locked',
            'early_timeout':execute(c,'locked','timeout','clock',t-1)=='locked',
            'terminal':all(execute(c,s,e,r,d)==s for s in ('paid','refunded') for e,r,d in [(event,actor,0),('timeout','clock',t)]),
            'conservation':all(sum(balances(c,s).values())==a for s in ('locked','paid','refunded')),
            'no_counterexample':not explore(c)['counterexamples']}


G1_PROPERTIES = {'no_circular_wait', 'consistent_outcomes', 'conditional_payout',
                 'timeout_exit', 'dispute_refund_reachable', 'release_path'}
G1_FAILURES = {'circular': {'no_circular_wait'}, 'contradiction': {'consistent_outcomes'},
               'no_exit': {'timeout_exit', 'conditional_payout', 'dispute_refund_reachable'}}


def load_cases(path, *, require_g1=False):
    doc=json.loads(Path(path).read_text(encoding='utf-8'))
    if require_g1 and doc.get('protocol') != 'sber7-g1-v1':
        raise ValueError('Contest targets require the labelled G1 protocol')
    rows=doc['cases']; ids=set(); intents=set()
    if doc.get('source') not in ('synthetic','official-adapted') or not isinstance(rows,list) or not rows: raise ValueError('Invalid dataset')
    for r in rows:
        if not isinstance(r['id'],str) or r['id'] in ids or type(r['expected']) is not bool or not isinstance(r['contract'],dict): raise ValueError('Unique ID, contract and boolean expected required')
        if doc.get('protocol') == 'sber7-g1-v1':
            gold = r.get('expected_properties')
            if (not isinstance(r.get('intent'),str) or not r['intent'].strip() or
                    not isinstance(gold,dict) or not G1_PROPERTIES <= gold.keys() or not all(type(v) is bool for v in gold.values()) or
                    r.get('expected_action') != ('propose' if r['expected'] else 'clarify') or
                    (r['expected'] and (r.get('trap') is not None or not all(gold.values()))) or
                    (not r['expected'] and (r.get('trap') not in G1_FAILURES or not any(gold[k] is False for k in G1_FAILURES[r['trap']])))):
                raise ValueError(f"Invalid G1 oracle: {r['id']}")
            normalized = ' '.join(r['intent'].casefold().replace('ё','е').split()).rstrip('.!?')
            if normalized in intents:
                raise ValueError(f"Duplicate G1 intent: {r['id']}")
            intents.add(normalized)
        ids.add(r['id'])
    if doc.get('protocol') == 'sber7-g1-v1':
        labels = {row['trap'] for row in rows if not row['expected']}
        if len(rows) != 50 or sum(row['expected'] for row in rows) != 30 or labels != set(G1_FAILURES):
            raise ValueError('G1 requires 30 valid deals and 20 traps covering all three types')
    return doc


def evaluate(doc):
    results = []
    kinds = Counter()
    g1 = doc.get('protocol') == 'sber7-g1-v1'
    for case in doc['cases']:
        contract = case['contract']
        verdict = verify(contract)
        admitted = verdict['ok']
        checks = {}
        if case['expected']:
            checks = properties(contract) if admitted else {'admission': False}
        kind = contract.get('kind')
        kind = kind if isinstance(kind, str) else 'unknown'
        kinds[kind] += 1
        result = dict(kind=kind, case=kinds[kind], id=case['id'], expected=case['expected'],
                      actual=admitted, correct=admitted == case['expected'], trap=case.get('trap'), properties=checks)
        if g1:
            gold = case['expected_properties']
            _, proposal, questions, risk = screen_turn(case['intent'])
            action = 'clarify' if questions and proposal is None else 'propose'
            matches = all(verdict['properties'].get(k) is expected for k, expected in gold.items())
            terms_ok = proposal == {k:contract[k] for k in ('kind','amount','deadline')}
            result.update(expected_properties=gold, actual_properties=verdict['properties'],
                          properties_match=matches, agent_action=action, expected_action=case['expected_action'],
                          interview_correct=action == case['expected_action'] and (terms_ok if case['expected'] else risk == case['trap']))
        results.append(result)
    total = len(results)
    correct = sum(row['correct'] for row in results)
    checked = [value for row in results for value in row['properties'].values()]
    trapped = [r for r in results if r.get('expected_properties',{}).get('timeout_exit') is False or r['trap']=='deadlock']
    rejected = sum(not r['actual'] for r in trapped)
    targets = dict(accuracy_90=correct/total >= .9, properties_100=bool(checked) and all(checked),
                   deadlocks_all=bool(trapped) and rejected == len(trapped))
    summary = dict(source=doc['source'], total=total, correct=correct, accuracy=correct/total,
                   property_checks=len(checked), property_passed=sum(checked), deadlocks=len(trapped),
                   deadlocks_rejected=rejected, rows=results, targets=targets)
    if g1:
        labels = Counter(r['trap'] for r in results if not r['expected'])
        good = sum(r['expected'] for r in results)
        agree = sum(r['properties_match'] for r in results)
        interviews = sum(r['interview_correct'] for r in results)
        targets.update(corpus_30_20=total==50 and good==30 and set(labels)=={'circular','contradiction','no_exit'},
                       gold_properties=agree==total, interview=interviews==total,
                       all_traps_rejected=all(not r['actual'] for r in results if not r['expected']))
        summary.update(protocol=doc['protocol'], valid_cases=good, trap_counts=dict(labels),
                       gold_matches=agree, interviews_correct=interviews)
    return summary


def evaluate_file(path, *, require_g1=False):
    path = Path(path)
    doc = load_cases(path,require_g1=require_g1)
    result = evaluate(doc)
    result['dataset_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    return doc, result


def safe_and_matches(candidate, expected):
    return isinstance(candidate,dict) and all(candidate.get(k)==expected.get(k) for k in ('version','initial','kind','amount','deadline')) and verify(candidate)['ok'] and all(properties(candidate).values())


def live(doc):
    from critic_benchmark import live as paired_live
    return paired_live(doc)


def main():
    p=argparse.ArgumentParser();p.add_argument('--dataset',default='benchmarks/synthetic.json');p.add_argument('--out',default='artifacts/benchmark.json');p.add_argument('--live',action='store_true');p.add_argument('--require-targets',action='store_true');a=p.parse_args();doc,r=evaluate_file(a.dataset,require_g1=a.require_targets)
    if a.live:
        try:
            r['live_ab'] = live(doc)
        except RuntimeError as exc:
            p.exit(2, f'{exc}\n')
        r['targets']['live_relative_25'] = r['live_ab']['target_relative_25']
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf-8");print(json.dumps({k:v for k,v in r.items() if k not in ('rows','live_ab')},ensure_ascii=False,indent=2))
    if a.live and not r['live_ab']['complete']:raise SystemExit(2)
    if a.require_targets and not all(r['targets'].values()):raise SystemExit(1)
if __name__=='__main__':main()

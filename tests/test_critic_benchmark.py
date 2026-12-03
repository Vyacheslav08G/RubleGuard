import json
from copy import deepcopy
import pytest
from ai_engine import ai
import critic_benchmark as cb
from technical.engine import compose
from test_autonomous import owner, drain, get
from test_accounts import backend
from ai_engine import agent_runtime as rt


def test_paired_metric_counts_regressions_and_ceiling():
    rows=[dict(baseline_ok=True,cycle_ok=True)]*3+[dict(baseline_ok=False,cycle_ok=True),dict(baseline_ok=True,cycle_ok=False)]
    r=cb.measure(rows)
    assert r['gains']==r['regressions']==1 and r['relative_pct']==0 and r['absolute_pp']==0
    assert r['max_possible_relative_pct']==25
    assert not cb.measure([dict(baseline_ok=False,cycle_ok=True)])['target_relative_25']
    assert not cb.measure(rows,complete=False)['target_relative_25']


def test_relative_is_not_percentage_points():
    r=cb.measure([dict(baseline_ok=True,cycle_ok=True)]*7+[dict(baseline_ok=False,cycle_ok=True)]*2+[dict(baseline_ok=False,cycle_ok=False)])
    assert r['target_relative_25'] and not r['target_absolute_25pp']
    assert r['absolute_pp']==20


@pytest.mark.parametrize('term,value',[('amount',23456),('deadline',8),('kind','service')])
def test_revision_cannot_change_existing_terms(term,value):
    c=compose('delivery',12345,7);terms={k:c[k] for k in cb.TERMS};terms[term]=value
    wrong=compose(**terms)
    assert cb.choose_revision(c,wrong)==(c,'retain_initial')
    damaged=compose('delivery',12345,7,'deadlock')
    assert cb.choose_revision(damaged,wrong)==(None,'reject')


def test_invalid_generation_gets_critique_and_repair(monkeypatch):
    c=compose('service',12345,7)
    responses=iter(['not json','missing contract',json.dumps(c)])
    prompts=[]
    def chat(prompt,*a,**kw):
        prompts.append(prompt)
        return {'mode':'gigachat','answer':next(responses)}
    monkeypatch.setattr(ai,'chat',chat)
    r=cb.live_row({'id':'secret-id','intent':'public intent','expected':True,'contract':c},0)
    assert r['api_complete'] and not r['baseline_ok'] and r['cycle_ok'] and r['calls']==3
    assert all('secret-id' not in p and '12345' not in p for p in prompts)


def test_incomplete_api_run_is_not_target(monkeypatch,tmp_path):
    c=compose('delivery',100,1);doc={'source':'synthetic','cases':[dict(id='case',intent='test',expected=True,contract=c)]}
    monkeypatch.setattr(ai,'configured',lambda:True)
    def fail(*a,**kw):raise OSError('network')
    monkeypatch.setattr(ai,'chat',fail);p=tmp_path/'checkpoint.json'
    r=cb.live(doc,checkpoint=p);assert not r['complete'] and not r['target_relative_25'] and p.exists()
    answers=iter([json.dumps(c),'valid',json.dumps(c)])
    monkeypatch.setattr(ai,'chat',lambda *a,**kw:{'mode':'gigachat','answer':next(answers)})
    r=cb.live(doc,checkpoint=p,resume=True);assert r['complete'] and r['a_correct']==r['b_correct']==1
    with pytest.raises(ValueError):cb.live(doc,checkpoint=p,resume=True,repeats=2)


def test_imported_draft_actual_mcp(owner):
    api,uid=owner;c=compose('delivery',15000000,7,'deadlock')
    payload=dict(kind='delivery',amount=15000000,deadline=7,mode='offline',draft=c)
    status,task,_=api('/api/account/agent-tasks/create',payload);assert status==201
    assert task['candidate']==c
    r=drain(uid);assert r['status']=='ready' and r['candidate']==compose('delivery',15000000,7)
    assert 'compose_contract' not in [s['tool'] for s in r['steps']]
    repair=next(s for s in r['steps'] if s['tool']=='repair_contract')
    assert repair['before_sha256']!=repair['after_sha256'] and repair['elapsed_ms']>=0
    assert all(x['after_sha256']==y['before_sha256'] for x,y in zip(r['steps'],r['steps'][1:]))
    payload['amount']=1;assert api('/api/account/agent-tasks/create',payload)[0]==400


def test_planner_cannot_mutate_state():
    c=compose('delivery',100,1);state=dict(terms=dict(kind='delivery',amount=100,deadline=1),candidate=c,mode='offline',steps=[],verified=None,critic=None,simulated=False)
    def planner(s):s['terms']['amount']=1;return 'finish'
    assert rt.step(state,choose=planner)=='queued' and state['terms']['amount']==100


def test_ablation_separates_deterministic_repair(monkeypatch):
    good=compose('delivery',100,1);bad=compose('delivery',100,1,'deadlock')
    answers=iter([json.dumps(bad),'нет возврата',json.dumps(bad)])
    monkeypatch.setattr(ai,'chat',lambda *a,**kw:{'mode':'gigachat','answer':next(answers)})
    monkeypatch.setattr(cb.orchestration,'call',lambda *a,**kw:{'contract':good})
    r=cb.live_row({'id':'case','intent':'public','expected':True,'contract':good},0)
    assert r['cycle_ok'] and not r['llm_only_ok'] and not r['baseline_ok']


def test_strict_prompt_has_schema_and_no_case_reference(monkeypatch):
    good=compose('delivery',12345,7)
    bad=json.dumps(good).replace('"amount": 12345', '"amount": 12345, "confirmations": {}')
    responses=iter([bad,'лишнее поле confirmations',json.dumps(good)])
    requests=[]
    def chat(prompt,*a,**kw):
        requests.append((prompt,kw['system']))
        return {'mode':'gigachat','answer':next(responses)}
    monkeypatch.setattr(ai,'chat',chat)
    r=cb.live_row({'id':'hidden-case-id','intent':'public intent','expected':True,'contract':good},0)
    assert not r['baseline_ok'] and r['cycle_ok']
    assert r['raw_revision']==json.dumps(good)
    assert r['baseline_verifier_errors'] and not r['revision_verifier_errors']
    for prompt,system in requests:
        assert 'hidden-case-id' not in prompt+system
        assert '12345' not in system
        assert 'window' in system and '"before"' in system and '"after"' in system
    assert 'комментариев //' in requests[0][1]
    assert 'paired-v22.1' in cb.PROTOCOL


def test_competition_live_target_cannot_pass_without_uplift(monkeypatch,tmp_path):
    import competition
    import sys
    monkeypatch.setattr(competition,'evaluate_file',lambda path: ({}, {'targets':{'accuracy_90':True}}))
    monkeypatch.setattr(competition,'live',lambda doc: {'complete':True,'target_relative_25':False})
    p=tmp_path/'report.json'
    monkeypatch.setattr(sys,'argv',['competition.py','--live','--require-targets','--out',str(p)])
    with pytest.raises(SystemExit) as exc:
        competition.main()
    assert exc.value.code==1
    assert not json.loads(p.read_text())['targets']['live_relative_uplift_25']

"""Independent reference semantics, exhaustive finite transition table and mutation tests."""
from copy import deepcopy
from itertools import product
import pytest
from technical.engine import compose, verify, execute, balances, simulate
from technical.modelcheck import explore
from technical.audit import repair
from ai_engine.experiment import parse
import competition; from ai_engine import ai

# Explicit reference table, not derived from engine.CLASSES or compose.
REFERENCE=[('delivery','delivery_confirmed','buyer'),('service','service_accepted','buyer'),('milestone','milestone_accepted','buyer'),('deposit','asset_returned','buyer'),('conditional','condition_confirmed','oracle')]

def fixture(kind,event,actor,amount=123456,deadline=7):
    return {'version':1,'kind':kind,'amount':amount,'deadline':deadline,'initial':'locked','rules':[
        {'source':'locked','event':event,'actor':actor,'window':'before','target':'paid','recipient':'seller'},
        {'source':'locked','event':'timeout','actor':'clock','window':'after','target':'refunded','recipient':'buyer'}]}

@pytest.mark.parametrize('kind,event,actor',REFERENCE)
@pytest.mark.parametrize('amount,deadline',[(1,1),(123456,7),(100_000_000_000_000,365)])
def test_transition_table(kind,event,actor,amount,deadline):
    c=fixture(kind,event,actor,amount,deadline)
    assert verify(c)['ok'] and not explore(c)['counterexamples']
    for state,ev,role,day in product(('locked','paid','refunded'),[x[1] for x in REFERENCE]+['timeout','unknown'],('buyer','seller','clock','oracle','unknown'),(0,deadline-1,deadline,deadline+1)):
        expected=state
        if state=='locked':
            if ev==event and role==actor and day<deadline: expected='paid'
            if ev=='timeout' and role=='clock' and day>=deadline: expected='refunded'
        actual=execute(c,state,ev,role,day)
        assert actual==expected
        b=balances(c,actual)
        assert sum(b.values())==amount and min(b.values())>=0
        assert b[{'locked':'escrow','paid':'seller','refunded':'buyer'}[actual]]==amount

MUTATIONS=[(0,'actor','seller'),(0,'actor','clock'),(0,'event','unknown'),(0,'window','after'),(0,'target','locked'),(0,'recipient','buyer'),(0,'source','paid'),(1,'actor','buyer'),(1,'window','before'),(1,'target','paid'),(1,'recipient','seller'),(1,'source','refunded')]
@pytest.mark.parametrize('kind,event,actor',REFERENCE)
@pytest.mark.parametrize('mutation',MUTATIONS)
def test_mutated_rules(kind,event,actor,mutation):
    c=fixture(kind,event,actor);i,k,v=mutation;c['rules'][i][k]=v
    assert not verify(c)['ok'] and explore(c)['counterexamples']
    with pytest.raises(ValueError): execute(c,'locked',event,actor,0)
    if mutation in ((0,'event','unknown'), (1,'recipient','seller')):
        # This would pay the seller on a different trigger, including timeout.
        with pytest.raises(ValueError, match='Уточните'):repair(c)
        return
    fixed=repair(c)['contract']; assert verify(fixed)['ok'] and not explore(fixed)['counterexamples']
    assert all(fixed[k]==c[k] for k in ('amount','deadline','kind','initial','version'))

@pytest.mark.parametrize('kind,event,actor',REFERENCE)
@pytest.mark.parametrize('mutation',['missing_refund','missing_release','duplicate','terminal_replay','empty'])
def test_structural_mutations(kind,event,actor,mutation):
    c=fixture(kind,event,actor)
    if mutation=='missing_refund':c['rules'].pop()
    elif mutation=='missing_release':c['rules'].pop(0)
    elif mutation=='duplicate':c['rules'].append(deepcopy(c['rules'][0]))
    elif mutation=='terminal_replay':c['rules'].append(dict(c['rules'][0],source='paid'))
    else:c['rules']=[]
    assert not verify(c)['ok'];assert explore(c)['counterexamples']

@pytest.mark.parametrize('key,value',[('amount',True),('amount',0),('amount',1.0),('amount',10**15),('deadline',True),('deadline',0),('deadline',366),('kind',[]),('initial','paid'),('version',True),('rules',None),('extra','ignored')])
def test_malformed(key,value):
    c=fixture(*REFERENCE[0]);c[key]=value
    assert not verify(c)['ok'];assert explore(c)['counterexamples']

@pytest.mark.parametrize('value',[None,[],1,'contract',{},True])
def test_invalid_root(value):assert not verify(value)['ok'] and explore(value)['counterexamples']

@pytest.mark.parametrize('kind,event,actor',REFERENCE)
def test_replay(kind,event,actor):
    c=fixture(kind,event,actor);ev=lambda e,a,d:dict(event=e,actor=a,day=d)
    r=simulate(c,[ev(event,'seller',0),ev(event,actor,6),ev(event,actor,6),ev('timeout','clock',7)])
    assert r['state']=='paid' and len(r['trace'])==4 and r['balances']['seller']==c['amount']
    r=simulate(c,[ev(event,actor,7),ev('timeout','clock',7),ev(event,actor,8)])
    assert r['state']=='refunded' and r['balances']['buyer']==c['amount']
    with pytest.raises(ValueError):simulate(c,[ev(event,'seller',7),ev(event,actor,6)])

@pytest.mark.parametrize('raw',['{"amount":1,"amount":2}','{"amount":NaN}','[]','null'])
def test_json_reject(raw):
    with pytest.raises(ValueError):parse(raw)

def test_properties_distinct():
    c=fixture(*REFERENCE[0]);c['rules'].pop();p=verify(c)['properties']
    assert p['conservation'] and p['terminal_finality'] and not p['timeout_exit']

def test_live_scoring_without_gold_selection(monkeypatch):
    good=fixture(*REFERENCE[0]);wrong=dict(good,amount=999)
    answers=iter([good,{'comment':'test'},wrong]);import json
    monkeypatch.setattr(ai,'configured',lambda:True)
    monkeypatch.setattr(ai,'chat',lambda *a,**kw:{'mode':'gigachat','answer':json.dumps(next(answers))})
    r=competition.live({'source':'synthetic','cases':[{'id':'one','contract':good,'expected':True,'intent':'test'}]})
    assert r['a_correct']==1 and r['b_correct']==1 and r['rows'][0]['chosen']==good
    assert r['rows'][0]['decision']=='retain_initial'

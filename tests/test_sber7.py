"""Case 7 acceptance tests against production HTTP, worker and finite DSL."""
from collections import Counter
from pathlib import Path

import pytest

from ai_engine import ai, agent_runtime as rt, interview, purchase_dialogue
from ai_engine.deal_risks import assess_risk
from competition import load_cases
from technical.audit import repair
from technical.engine import CLASSES, compose, execute, simulate, verify
from technical.modelcheck import explore
from test_accounts import backend, client, person

DATA = load_cases(Path(__file__).resolve().parents[1] / 'benchmarks/synthetic.json')['cases']
TERMS = dict(kind='delivery', amount=50123, deadline=7)


def test_all_gold_cases_through_http(backend):
    # Separate sessions by deal class, within the normal per-user rate limit.
    users = {}
    for case in DATA:
        kind = case['contract']['kind']
        if kind not in users:
            users[kind] = client(backend)
            assert users[kind]('/api/account/register', person('jury_'+kind))[0] == 201
        send = users[kind]
        code, start, _ = send('/api/account/interview/start', {'mode':'offline'})
        assert code == 201
        item = {'id':start['id'], 'revision':0, 'message':case['intent']}
        code, turn, _ = send('/api/account/interview/message', item)
        assert code == 200, (case['id'], turn)
        if case['expected']:
            assert not turn['questions']
            assert turn['proposal'] == {key:case['contract'][key] for key in TERMS}
        else:
            assert turn['risk'] == case['trap'] and turn['questions'] and turn['proposal'] is None
            assert send('/api/account/interview/confirm', {'id':start['id'], 'revision':1})[0] == 409
        verdict = verify(case['contract'])
        assert verdict['ok'] is case['expected']
        for prop, expected in case['expected_properties'].items():
            assert verdict['properties'][prop] is expected
    assert Counter(row['expected'] for row in DATA) == {True:30, False:20}


def test_guard_persists_until_terms_replaced(backend, monkeypatch):
    send = client(backend)
    uid = send('/api/account/register',person('clarification'))[1]['user']['id']
    monkeypatch.setattr(ai, 'configured', lambda:True)
    monkeypatch.setattr(ai, 'chat', lambda *args, **kwargs:pytest.fail('Unexpected model call'))
    ident = interview.create(uid, 'gigachat')['id']
    dangerous = 'Перечислить продавцу без подтверждения поставки.'
    for index, message in enumerate([dangerous, '7 дней']):
        reply = interview.update(uid, ident, index, message)
        assert reply['risk']=='no_exit' and reply['questions'] and not reply['proposal']
    code, _, _ = send('/api/account/interview/message', dict(id=ident,revision=2,terms=TERMS))
    assert code == 409
    code, reply, _ = send('/api/account/interview/message',dict(id=ident,revision=2,terms=TERMS,replace_conditions=True))
    assert code == 200 and reply['proposal']==TERMS and not reply['questions'] and 'risk' not in reply
    assert send('/api/compose', dict(TERMS, intent=dangerous))[0] == 422


@pytest.mark.parametrize('bad,prop', [('circular','no_circular_wait'),('contradiction','consistent_outcomes'),
                                      ('unconditional','conditional_payout'),('deadlock','timeout_exit')])
def test_counterexamples_and_no_execution(bad,prop):
    contract = compose(**TERMS, trap=bad)
    assert not verify(contract)['properties'][prop]
    assert explore(contract)['counterexamples']
    with pytest.raises(ValueError):
        simulate(contract, [])


def test_explicit_dependencies_and_distinct_conditions():
    contract = compose(**TERMS)
    contract['requires'] = {'paid':['delivery_confirmed'], 'refunded':['timeout']}
    assert verify(contract)['ok']
    contract['requires'] = {'delivery_confirmed':['timeout']}
    assert not verify(contract)['properties']['supported_dependencies']
    contract['requires'] = {'paid':42}
    assert not verify(contract)['ok']
    assert assess_risk('Выплата обязательна при приёмке, выплата запрещена при браке.') is None
    assert assess_risk('Не перечислять деньги без подтверждения.') is None
    combined = compose(**TERMS, trap='contradiction')
    combined['rules'].append(dict(combined['rules'][0], source='paid'))
    with pytest.raises(ValueError, match='Уточните'):
        repair(combined)



@pytest.mark.parametrize('kind', CLASSES)
def test_dispute_boundaries_and_balance(kind):
    c = compose(kind, 150001, 7)
    event, actor = CLASSES[kind]
    assert execute(c,'locked','dispute_opened','seller',0) == 'locked'
    assert execute(c,'locked','dispute_opened','buyer',7) == 'locked'
    steps=[('dispute_opened','buyer',0),(event,actor,1),('timeout','clock',6),('timeout','clock',7),(event,actor,8)]
    run = simulate(c,[dict(event=e, actor=a, day=d) for e,a,d in steps])
    assert [s['to'] for s in run['trace']] == ['disputed']*3+['refunded']*2
    assert run['balances'] == {'buyer':150001,'escrow':0,'seller':0}
    assert all(sum(s['balances'].values())==150001 for s in run['trace'])


@pytest.mark.parametrize('first',['confirm','dispute'])
def test_first_decision_wins(backend,monkeypatch,first):
    a,b=client(backend),client(backend)
    uid=a('/api/account/register',person('buyer'))[1]['user']['id']
    b('/api/account/register',person('observer'))
    ident=interview.create(uid,'offline')['id']
    interview.update(uid,ident,0,terms=TERMS)
    interview.confirm(uid,ident,1)
    for _ in range(12):
        if not rt.run_once():break
    rt.approve(uid,ident,300)
    body={'id':ident}
    dispute='/api/account/agent-tasks/dispute'
    confirm='/api/account/agent-tasks/enqueue-event'
    assert b(dispute,body)[0]==404
    if first=='dispute':
        assert a(dispute,body)[1] == {'state':'disputed','duplicate':False}
        assert a(dispute,body)[1]['duplicate'] is True
        assert a(confirm,dict(body,event_id='one'))[0] == 409
    else:
        assert a(confirm,dict(body,event_id='one'))[0]==200
        assert a(dispute,body)[0]==409
    due=rt.listing(uid)[0]['monitor']['due']
    monkeypatch.setattr(rt,'stamp',lambda:due)
    assert rt.run_once()
    m=rt.listing(uid)[0]['monitor']
    assert m['state']==('refunded' if first=='dispute' else 'paid') and not rt.run_once()
    if first=='dispute':
        assert [s['to'] for s in m['trace']]==['disputed','refunded']
        assert m['balances']==dict(escrow=0,buyer=TERMS['amount'],seller=0)
        assert a(dispute,body)[1] == {'state':'refunded','duplicate':True}


def test_upfront_prepayment_risk_and_ordinary_purchase(backend):
    send = client(backend)
    dangerous = 'Покупаю б/у iPhone за 45 000 ₽ на Авито, доставка СДЭК, продавец просит перевести всю предоплату сразу'
    assert assess_risk(dangerous) == 'no_exit'
    assert assess_risk('Оплата после получения товара, не переводить предоплату сразу.') is None
    assert send('/api/compose', dict(TERMS, intent=dangerous))[0] == 422
    _, proposal, questions = purchase_dialogue.step([], 'Покупаю б/у iPhone за 45 000 ₽, возврат через 7 дней')
    assert proposal is None and questions and 'Подтверждаете' in questions[0]
    _, proposal, questions = purchase_dialogue.step(
        [{'user': 'Покупаю б/у iPhone за 45 000 ₽, возврат через 7 дней', 'questions': questions}],
        'Да',
    )
    assert proposal == {'kind': 'delivery', 'amount': 4500000, 'deadline': 7} and not questions

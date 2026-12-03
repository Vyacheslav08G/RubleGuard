"""Case 7 regressions on examples outside the frozen G1 dataset."""
import json
from pathlib import Path
import sys

import pytest

from ai_engine import agent, experiment, orchestration
from ai_engine.deal_risks import assess_risk
from competition import load_cases
from technical.audit import repair
from technical.engine import compose, verify
from technical.modelcheck import explore
import competition
from test_accounts import backend

DATASET = Path(__file__).resolve().parents[1] / 'benchmarks/synthetic.json'
TERMS = dict(kind='delivery', amount=32100, deadline=4)


@pytest.mark.parametrize(('text', 'risk'), [
    ('Без подтверждения получения товара перечислить деньги продавцу.', 'no_exit'),
    ('Продавец не отправит товар, пока не поступит оплата. Покупатель платит после получения.', 'circular'),
    ('При приёмке выплата обязательна. При приёмке выплата запрещена.', 'contradiction'),
    ('При подписанном акте выплата обязательна. При браке выплата запрещена.', None),
    ('Без подтверждения получения товара не перечислять деньги.', None),
    ('Без подтверждения получения товара нельзя перечислить деньги.', None),
    ('Возврат запрещён до срока, после него обязателен.', None),
    ('Не перечислять деньги без приёмки, но выплатить без подтверждения поставки.', 'no_exit'),
])
def test_unseen_russian_conditions(text, risk):
    assert assess_risk(text) == risk
    result = agent.run(dict(TERMS, intent=text, source='manual'))
    if risk:
        assert result['status']=='needs_input' and result['questions'] and not result.get('candidate')
    else:
        assert result['status']=='ready'


@pytest.mark.parametrize('trap', ['circular','contradiction','unconditional'])
def test_lab_cannot_rewrite_ambiguous_contract(monkeypatch, trap):
    original=compose(**TERMS, trap=trap)
    if trap=='unconditional':
        original['rules'][0]['event']='invoice_issued'
    monkeypatch.setattr(experiment,'configured',lambda:True)
    monkeypatch.setattr(experiment,'chat',lambda *a, **k:pytest.fail('Unexpected model call'))
    result=experiment.compare(original)
    assert not result['accepted'] and result['questions'] and not result.get('candidate')
    with pytest.raises(ValueError):
        repair(original)
    from critic_benchmark import choose_revision
    assert choose_revision(original,compose(**TERMS)) == (None,'clarify')


@pytest.mark.parametrize('offline_stage', ['critique','revision'])
def test_experiment_requires_two_live_responses(monkeypatch, offline_stage):
    good = compose(**TERMS)
    offline = dict(mode='offline',answer=json.dumps(good))
    replies = iter([offline] if offline_stage=='critique' else [dict(mode='gigachat',answer='OK'), offline])
    monkeypatch.setattr(experiment,'configured',lambda:True)
    monkeypatch.setattr(experiment,'chat',lambda *args, **kwargs:next(replies))
    result=experiment.compare(good)
    assert not result['measured'] and not result['accepted']


def test_mcp_compose_honours_the_same_text_as_the_website():
    with pytest.raises(ValueError):
        orchestration.call('compose_contract',dict(TERMS,intent='Без подтверждения поставки перечислить деньги.'))
    assert orchestration.call('compose_contract',TERMS)==compose(**TERMS)


def test_mcp_repair_requires_consent_to_change_explicit_refund_policy():
    original = compose(**TERMS, trap='deadlock')
    with pytest.raises(ValueError,match='возврат'):
        orchestration.call('repair_contract',{'contract':original,'intent':'Даже при просрочке возврат запрещён.'})
    assert verify(orchestration.call('repair_contract',{'contract':original})['contract'])['ok']


def test_another_reachable_reserve_cannot_hide_behind_a_successful_path():
    c=compose(**TERMS)
    c['rules'].append(dict(source='locked', event='pause', actor='buyer', window='before',
                           target='pending', recipient='escrow'))
    result=explore(c)
    assert not result['verdict']['ok']
    assert not result['no_deadlock']
    trace=result['counterexamples']['Резерв без достижимого расчёта']
    assert trace[-1]['to']=='pending' and trace[-1]['event']=='pause'
    assert explore(compose(**TERMS))['no_deadlock'] is True


def test_disputed_timeout_with_blocked_dependency_has_a_witness():
    c=compose(**TERMS)
    c['requires']={'timeout':['paid']}
    assert not verify(c)['properties']['dispute_refund_reachable']
    report=explore(c)
    assert report['no_deadlock'] is False
    trace=report['counterexamples']['Возврат после открытия спора недостижим']
    assert any(step.get('to')=='disputed' for step in trace)


@pytest.mark.parametrize('defect', ['missing_property','wrong_trap_property','copied_intent'])
def test_g1_oracle_cannot_be_weakened(tmp_path,defect):
    doc=json.loads(DATASET.read_text(encoding='utf-8'))
    if defect=='missing_property':
        doc['cases'][0]['expected_properties'].pop('dispute_refund_reachable')
    elif defect=='wrong_trap_property':
        circular=next(row for row in doc['cases'] if row['trap']=='circular')
        circular['expected_properties']['no_circular_wait']=True
    else:
        doc['cases'][1]['intent']='  '+doc['cases'][0]['intent'].upper()+'  '
    path=tmp_path/'cases.json'
    path.write_text(json.dumps(doc),encoding='utf-8')
    with pytest.raises(ValueError):
        load_cases(path)


@pytest.mark.parametrize(('uplift','exit_code'), [(False,1),(True,0)])
def test_full_live_acceptance_includes_relative_uplift(monkeypatch,tmp_path,uplift,exit_code):
    report={'complete':True,'target_relative_25':uplift,'target_absolute_25pp':False}
    monkeypatch.setattr(competition,'live',lambda doc:report)
    dest=tmp_path/'out.json'
    monkeypatch.setattr(sys,'argv',['competition','--live','--require-targets','--out',str(dest)])
    if exit_code:
        with pytest.raises(SystemExit) as exc:competition.main()
        assert exc.value.code==exit_code
    else:
        competition.main()
    assert json.loads(dest.read_text(encoding='utf-8'))['targets']['live_relative_25'] is uplift

def test_contest_targets_require_a_full_labelled_corpus(tmp_path):
    doc=json.loads(DATASET.read_text(encoding='utf-8'))
    path=tmp_path/'cases.json'
    doc['cases'].pop()
    path.write_text(json.dumps(doc),encoding='utf-8')
    with pytest.raises(ValueError):load_cases(path,require_g1=True)
    doc.pop('protocol')
    path.write_text(json.dumps(doc),encoding='utf-8')
    with pytest.raises(ValueError):load_cases(path,require_g1=True)
    assert load_cases(path)['source']=='synthetic'


def test_missing_credentials_do_not_publish_live_results(monkeypatch, tmp_path, capsys):
    from ai_engine import ai
    monkeypatch.setattr(ai,'configured',lambda:False)
    dest=tmp_path/'live.json'
    monkeypatch.setattr(sys,'argv',['competition','--live','--require-targets','--out',str(dest)])
    with pytest.raises(SystemExit) as exc:
        competition.main()
    assert exc.value.code==2 and not dest.exists()
    assert 'no live measurements' in capsys.readouterr().err


def test_pilot_cannot_claim_full_live_target(monkeypatch):
    import critic_benchmark as cb
    doc=load_cases(DATASET)
    monkeypatch.setattr(cb.ai,'configured',lambda:True)
    baseline=iter([True,False])
    monkeypatch.setattr(cb,'live_row',lambda r,i:dict(id=r['id'],repeat=i,baseline_ok=next(baseline),
                        cycle_ok=True,llm_only_ok=True,calls=3,api_complete=True))
    result=cb.live(doc,limit=2)
    assert not result['llm_only_ablation']['target_relative_25']
    assert result['complete'] and result['relative_pct']==100
    assert not result['full_sample'] and not result['target_relative_25']


def test_simultaneous_buyer_decisions_settle_only_once(backend, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from ai_engine import agent_runtime as rt
    from test_accounts import client, person
    from test_autonomous import drain

    first, second = client(backend), client(backend)
    account = person('dispute_race')
    code, registered, _ = first('/api/account/register', account)
    assert code == 201 and second('/api/account/login', account)[0] == 200
    uid = registered['user']['id']
    code, created, _ = first('/api/account/agent-tasks/create', dict(TERMS, mode='offline'))
    ident = created['id']
    assert code == 201 and drain(uid)['status']=='ready'
    rt.approve(uid,ident,300)
    due = rt.listing(uid)[0]['monitor']['due']
    barrier = Barrier(2)

    def send(api, route, payload):
        barrier.wait(timeout=5)
        return api('/api/account/agent-tasks/' + route, payload)[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        dispute = pool.submit(send,first,'dispute',{'id':ident})
        payout = pool.submit(send,second,'enqueue-event',{'id':ident,'event_id':'delivery-received'})
    assert sorted([dispute.result(),payout.result()]) == [200,409]
    monkeypatch.setattr(rt,'stamp',lambda:due)
    assert rt.run_once() and not rt.run_once()
    m=rt.listing(uid)[0]['monitor']
    recipient='buyer' if dispute.result()==200 else 'seller'
    assert m['balances'][recipient]==TERMS['amount'] and m['balances']['escrow']==0
    assert sum(m['balances'].values())==TERMS['amount']

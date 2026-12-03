import json,sys,subprocess,threading,os
from pathlib import Path
import pytest
from technical import accounts; from ai_engine import agent_runtime as rt; from ai_engine import planner; from ai_engine import ai
from test_accounts import backend,client,person
from technical.engine import compose

@pytest.fixture
def owner(backend):
    a=client(backend);status,result,_=a('/api/account/register',person('workeruser'));assert status==201
    return a,result['user']['id']

def task(uid,trap=None,mode='offline'):
    return rt.create(uid,dict(kind='delivery',amount=15000000,deadline=7,mode=mode,trap=trap))['id']

def get(uid):return rt.listing(uid)[0]
def drain(uid,choose=None):
    for _ in range(15):
        if not rt.run_once(choose=choose):break
    return get(uid)

@pytest.mark.parametrize('trap',[None,'deadlock','unauthorized','double'])
def test_autonomous_actual_mcp(owner,trap):
    _,uid=owner;task(uid,trap);r=drain(uid)
    assert r['status']=='ready' and r['candidate']==compose('delivery',15000000,7)
    assert ('repair_contract' in [s['tool'] for s in r['steps']])==bool(trap)
    assert r['simulated'] and r['critic'] and r['verified']


def test_model_controls_order(owner,monkeypatch):
    _,uid=owner;monkeypatch.setattr(ai,'configured',lambda:True);task(uid,'deadlock','gigachat')
    # Different valid order; chooses based on observations, not the offline policy.
    def decision(s):
        if not s['candidate']:return 'compose_contract'
        if s['critic'] is None:return 'critic'
        if s['critic'] is False:return 'repair_contract'
        if not s['simulated']:return 'simulate_contract'
        if s['verified'] is None:return 'verify_contract'
        return 'finish'
    def fake_provider(url,raw,headers):
        payload=json.loads(raw);assert payload['function_call']=='auto'
        state=json.loads(payload['messages'][1]['content'])
        assert state['candidate'] is not None
        chosen = decision(state)
        assert chosen in {fn['name'] for fn in payload['functions']}
        return {'choices':[{'message':{'function_call':{'name':chosen,'arguments':{}}}}]}
    monkeypatch.setattr(ai,'request',fake_provider);monkeypatch.setattr(ai,'token',lambda:'test-token')
    monkeypatch.setattr(ai,'chat',lambda *a,**kw:{'mode':'gigachat','answer':json.dumps({'decision':'ok','notes':['test']})})
    r=drain(uid);assert r['status']=='ready'
    assert [s['tool'] for s in r['steps']]==['compose_contract','critic','repair_contract','critic','simulate_contract','verify_contract','finish']


def test_no_premature_finish_and_loop(owner):
    _,uid=owner;task(uid);r=drain(uid,lambda s:'finish')
    assert r['status']=='failed' and len(r['steps'])==rt.MAX_STEPS and r['candidate'] is None


def test_invalid_tool_bounded_retry(owner,monkeypatch):
    _,uid=owner;task(uid);now=10000000000;monkeypatch.setattr(rt,'stamp',lambda:now)
    for _ in range(3):
        rt.run_once(choose=lambda s:'shell');now+=100
    r=get(uid);assert r['status']=='failed' and r['failures']==3 and not r['steps']


def test_restart_and_stale_worker(owner,monkeypatch):
    _,uid=owner;task(uid);assert rt.run_once();assert len(get(uid)['steps'])==1
    old=rt.claim();assert old
    assert rt.claim() is None
    fresh=rt.claim(old['available_at']+rt.LEASE+5);assert fresh
    assert not rt.save(old,json.loads(old['payload']),'failed')
    s=json.loads(fresh['payload']);status=rt.step(s);assert rt.save(fresh,s,status)
    assert drain(uid)['status']=='ready'


def test_background_timeout_owner_isolation(owner,monkeypatch,backend):
    a,uid=owner;ident=task(uid);assert drain(uid)['status']=='ready'
    b=client(backend);assert b('/api/account/register',person('another'))[0]==201
    assert b('/api/account/agent-tasks')[1]['tasks']==[]
    assert b('/api/account/agent-tasks/approve',{'id':ident,'seconds':5})[0]==404
    assert a('/api/account/agent-tasks/approve',{'id':ident,'seconds':5})[0]==200
    assert a('/api/account/agent-tasks/approve',{'id':ident,'seconds':5})[0]==409
    assert not rt.run_once();due=get(uid)['monitor']['due'];monkeypatch.setattr(rt,'stamp',lambda:due)
    assert rt.run_once();r=get(uid);assert r['status']=='completed' and r['monitor']['balances']=={'escrow':0,'buyer':15000000,'seller':0}
    assert not rt.run_once();assert a('/api/account/agent-tasks/confirm-event',{'id':ident})[0]==409
    late_event = {'id': ident, 'event_id': 'delivery-after-refund'}
    assert a('/api/account/agent-tasks/enqueue-event', late_event)[0] == 409
    assert not rt.run_once()
    status, result, _ = a('/api/account/agent-tasks')
    assert status == 200
    closed = next(item for item in result['tasks'] if item['id'] == ident)
    assert closed['status'] == 'completed'
    assert closed['monitor']['state'] == 'refunded'
    assert closed['monitor']['balances'] == {'escrow': 0, 'buyer': 15000000, 'seller': 0}
    assert sum('срок истёк' in x['title'] for x in a('/api/account/notifications')[1]['notifications'])==1


def test_confirmation_before_deadline(owner):
    a,uid=owner;ident=task(uid);drain(uid);rt.approve(uid,ident,300)
    assert a('/api/account/agent-tasks/confirm-event',{'id':ident})[1]['state']=='locked'
    assert rt.run_once()
    assert a('/api/account/agent-tasks/confirm-event',{'id':ident})[1]['duplicate'] is True
    assert get(uid)['monitor']['balances']['seller']==15000000
    assert not rt.run_once()


def test_cancel_fences_worker(owner):
    a,uid=owner;ident=task(uid);row=rt.claim()
    assert a('/api/account/agent-tasks/cancel',{'id':ident})[0]==200
    assert not rt.save(row,json.loads(row['payload']),'ready')
    assert get(uid)['status']=='cancelled'


def test_fresh_task_creates_draft_without_a_model_call(monkeypatch):
    monkeypatch.setattr(ai, 'configured', lambda: True)
    monkeypatch.setattr(ai, 'completion', lambda _: pytest.fail('unexpected GigaChat call'))
    assert planner.choose({'candidate': None}) == 'compose_contract'


def test_native_function_payload(monkeypatch):
    monkeypatch.setattr(ai,'configured',lambda:True);monkeypatch.setattr(ai,'token',lambda:'test-token')
    draft = compose('delivery', 1500000, 7)
    def request(url,data,headers):
        p=json.loads(data);assert p['function_call']=='auto'
        assert {fn['name'] for fn in p['functions']} == {'verify_contract', 'critic', 'search_knowledge'}
        assert json.loads(p['messages'][1]['content'])['candidate'] == draft
        return {'choices':[{'message':{'function_call':{'name':'verify_contract','arguments':{}}}}]}
    monkeypatch.setattr(ai,'request',request);assert planner.choose({'candidate':draft})=='verify_contract'

@pytest.mark.parametrize('fc',[{'name':'shell','arguments':{}},{'name':'verify_contract','arguments':{'amount':1}},{'name':'finish','arguments':{}},{'name':'compose_contract','arguments':{}},{'name':'critic','arguments':'oops'},None])
def test_native_reject_bad_function(monkeypatch,fc):
    monkeypatch.setattr(ai,'configured',lambda:True);monkeypatch.setattr(ai,'token',lambda:'test-token');monkeypatch.setattr(ai,'request',lambda *a:{'choices':[{'message':{'function_call':fc}}]})
    with pytest.raises(planner.PlanError):planner.choose({'candidate':compose('delivery',1500000,7)})


def test_resume_requires_review_of_the_current_draft():
    draft = compose('delivery', 1500000, 7)
    state = dict(candidate=draft, verified=True, critic=True, simulated=True,
                 require_llm_review=True, llm_review={'decision':'ok', 'sha256':rt.fingerprint(draft)},
                 steps=[{'tool':'search_knowledge'}])
    assert planner.available_tools(state) == ['finish']
    state['candidate'] = compose('delivery', 1500000, 14)
    assert planner.available_tools(state) == ['critic']


def test_two_claims_only_one(owner):
    _,uid=owner;task(uid);out=[]
    ts=[threading.Thread(target=lambda:out.append(rt.claim())) for _ in range(2)]
    for t in ts:t.start()
    for t in ts:t.join()
    assert len(out)==2 and sum(x is not None for x in out)==1


def test_real_worker_process(tmp_path,monkeypatch):
    db=tmp_path/'worker.sqlite3';monkeypatch.setattr(accounts,'DB',db);accounts.init();from technical import platform_extra;platform_extra.init();rt.init()
    uid=accounts.register(person('workeruser'))['id'];task(uid,'deadlock')
    # Each step is executed by a newly launched OS process, proving persisted checkpoints.
    cmd=[sys.executable,'-c',f'from technical import accounts; from pathlib import Path; accounts.DB=Path({str(db)!r}); import worker; worker.main()','--once']
    for _ in range(12):
        subprocess.run(cmd,check=True,timeout=15,capture_output=True)
        if get(uid)['status']=='ready':break
    assert get(uid)['status']=='ready'
    rt.approve(uid,get(uid)['id'],5)
    import time
    time.sleep(5.2)  # real wall-clock deadline, no HTTP client
    subprocess.run(cmd,check=True,timeout=15,capture_output=True)
    assert get(uid)['monitor']['state']=='refunded'

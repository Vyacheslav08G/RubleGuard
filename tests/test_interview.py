import json
import pytest
from technical import accounts; from ai_engine import ai; from ai_engine import interview; from ai_engine import agent_runtime as rt; from ai_engine import planner
from technical.engine import compose
from test_accounts import backend,client,person

TERMS={'kind':'delivery','amount':15000000,'deadline':7}

def test_site_interview_to_worker(backend,monkeypatch):
    a,b=client(backend),client(backend)
    uid=a('/api/account/register',person('interviewer'))[1]['user']['id']; b('/api/account/register',person('outsider'))
    status,t,_=a('/api/account/interview/start',{'mode':'offline'});assert status==201
    ident=t['id'];assert not rt.run_once()
    assert b('/api/account/interview/message',{'id':ident,'revision':0,'terms':TERMS})[0]==404
    assert a('/api/account/interview/confirm',{'id':ident,'revision':0})[0]==409
    assert a('/api/account/interview/message',{'id':ident,'revision':0,'terms':TERMS})[0]==200
    assert a('/api/account/interview/message',{'id':ident,'revision':0,'terms':TERMS})[0]==409
    assert a('/api/account/interview/confirm',{'id':ident,'revision':1,'trap':'deadlock'})[0]==200
    assert a('/api/account/interview/confirm',{'id':ident,'revision':1})[0]==409
    for _ in range(12):
        if not rt.run_once():break
    t=rt.listing(uid)[0];assert t['status']=='ready' and t['candidate']==compose(**TERMS)
    assert t['interview']['messages'] and 'repair_contract' in [s['tool'] for s in t['steps']]
    rt.approve(uid,ident,5);monkeypatch.setattr(rt,'stamp',lambda:rt.listing(uid)[0]['monitor']['due']);assert rt.run_once()
    t=rt.listing(uid)[0];assert t['monitor']['balances']['buyer']==TERMS['amount'];assert not rt.run_once()

@pytest.mark.parametrize('decision',['ok','review'])
def test_llm_interview_review(backend,monkeypatch,decision):
    a=client(backend);uid=a('/api/account/register',person('llmuser'))[1]['user']['id']
    monkeypatch.setattr(ai,'configured',lambda:True)
    calls=[]
    def fake(prompt,context=None,system=None,**kwargs):
        calls.append(system)
        if system.startswith('Интервьюер'):
            data=json.loads(prompt)
            if not data['history']:out={'proposal':None,'questions':['Какой срок?']}
            else:
                assert data['history'][0]['user']=='Поставка 150 тысяч';out={'proposal':TERMS,'questions':[]}
        elif system.startswith('Ты независимый аналитик'):out={'action':'propose',**TERMS}
        elif system.startswith('Сверь черновик'):out=compose(**TERMS)
        else:out={'decision':decision,'notes':['Проверено в тесте']}
        return {'mode':'gigachat','answer':json.dumps(out)}
    monkeypatch.setattr(ai,'chat',fake)
    t=interview.create(uid,'gigachat');ident=t['id'];t=interview.update(uid,ident,0,'Поставка 150 тысяч');assert t['questions'] and not t['proposal']
    t=interview.update(uid,ident,1,'7 дней');assert t['proposal']==TERMS
    interview.confirm(uid,ident,2)
    for _ in range(12):
        if not rt.run_once(choose=planner.offline):break
    t=rt.listing(uid)[0];assert t['status']==('ready' if decision=='ok' else 'needs_review');assert len(calls)==5
    assert t['llm_review']['sha256']==rt.fingerprint(t['candidate'])
    if decision=='review':
        with pytest.raises(accounts.AccountError):rt.approve(uid,ident,5)


def test_cancel_interview(backend):
    a=client(backend);uid=a('/api/account/register',person('canceltest'))[1]['user']['id'];t=interview.create(uid,'offline');rt.cancel(uid,t['id']);assert rt.listing(uid)[0]['status']=='cancelled';assert not rt.run_once()


def test_review_bound_to_contract():
    c=compose(**TERMS);s={'candidate':c,'require_llm_review':True,'llm_review':{'decision':'ok','sha256':rt.fingerprint(c)}};assert rt.review_ok(s);c['deadline']=8;assert not rt.review_ok(s)


def test_event_queue_is_idempotent(backend,monkeypatch):
    a,b=client(backend),client(backend);uid=a('/api/account/register',person('eventowner'))[1]['user']['id'];b('/api/account/register',person('eventother'))
    t=interview.create(uid,'offline');ident=t['id'];interview.update(uid,ident,0,terms=TERMS);interview.confirm(uid,ident,1)
    for _ in range(12):
        if not rt.run_once():break
    rt.approve(uid,ident,300);d={'id':ident,'event_id':'delivery-1'}
    assert b('/api/account/agent-tasks/enqueue-event',d)[0]==404
    assert a('/api/account/agent-tasks/enqueue-event',d)[1]['duplicate'] is False
    assert a('/api/account/agent-tasks/enqueue-event',d)[1]['duplicate'] is True
    assert rt.listing(uid)[0]['monitor']['state']=='locked'
    due=rt.listing(uid)[0]['monitor']['due'];monkeypatch.setattr(rt,'stamp',lambda:due+10)
    assert rt.run_once();assert rt.listing(uid)[0]['monitor']['state']=='paid'
    assert not rt.run_once();assert a('/api/account/agent-tasks/enqueue-event',d)[1]['duplicate'] is True
    assert a('/api/account/agent-tasks/enqueue-event',dict(d,event_id='other'))[0]==409
    assert sum('виртуальная выплата' in x['title'] for x in a('/api/account/notifications')[1]['notifications'])==1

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


def test_one_message_queues_without_execution(backend):
    a=client(backend);uid=a('/api/account/register',person('onechat'))[1]['user']['id']
    b=client(backend);b('/api/account/register',person('notowner'))
    t=a('/api/account/interview/start',{'mode':'offline'})[1];ident=t['id']
    d={'id':ident,'revision':0,'message':'Поставка на 150000 рублей, возврат через 7 дней','auto_prepare':True}
    assert b('/api/account/interview/message',d)[0]==404
    code,r,_=a('/api/account/interview/message',d)
    assert code==200 and r['status']=='queued' and r['interview']['auto_prepared']
    assert r['monitor'] is None and r['terms']==TERMS
    assert a('/api/account/interview/message',d)[0]==409
    assert a('/api/account/agent-tasks/approve',{'id':ident,'seconds':60})[0]==409
    for _ in range(12):
        if not rt.run_once():break
    r=rt.listing(uid)[0]
    assert r['status']=='ready' and r['monitor'] is None and r['candidate']==compose(**TERMS)
    assert r['verified'] and r['critic'] and r['simulated']
    assert {'compose_contract','verify_contract','critic','simulate_contract','finish'} <= {s['tool'] for s in r['steps']}
    assert b('/api/account/agent-tasks/approve',{'id':ident,'seconds':60})[0]==404
    assert a('/api/account/agent-tasks/approve',{'id':ident,'seconds':60})[0]==200


def test_one_message_asks_only_missing_and_preserves_risk(backend):
    a=client(backend);uid=a('/api/account/register',person('clarifychat'))[1]['user']['id']
    t=interview.create(uid,'offline');ident=t['id']
    r=interview.update(uid,ident,0,'Поставка на 150000 рублей',auto_prepare=True)
    assert r['status']=='interviewing' and r['questions'] and not r['proposal']
    assert not rt.run_once()
    r=interview.update(uid,ident,1,'7 дней',auto_prepare=True)
    assert r['status']=='queued' and r['terms']==TERMS and r['monitor'] is None
    t=interview.create(uid,'offline')
    r=interview.update(uid,t['id'],0,'Поставка за 5000 рублей. Возврат денег запрещён навсегда.',auto_prepare=True)
    assert r['status']=='interviewing' and r['risk'] and r['proposal'] is None
    r=interview.update(uid,t['id'],1,'7 дней',auto_prepare=True)
    assert r['status']=='interviewing' and r['risk'] and r['proposal'] is None


@pytest.mark.parametrize('decision',['ok','review'])
def test_one_message_gigachat_native_to_real_mcp(backend,monkeypatch,decision):
    a=client(backend);uid=a('/api/account/register',person('nativechat'))[1]['user']['id']
    monkeypatch.setattr(ai,'configured',lambda:True)
    calls=[]
    intent='Поставка товара за 150000 рублей. Оплата после подтверждения получения товара покупателем. Если за 7 дней товар не получен, вернуть деньги.'
    def complete(payload):
        calls.append(payload)
        functions={f['name'] for f in payload.get('functions',[])}
        if 'propose_terms' in functions:
            message={'function_call':{'name':'propose_terms','arguments':TERMS}}
        elif functions:
            state=json.loads(payload['messages'][1]['content'])
            name=planner.offline(state)
            assert name in functions
            message={'function_call':{'name':name,'arguments':{}}}
        else:
            assert payload['messages'][0]['content'].startswith('Независимый LLM-критик')
            message={'content':json.dumps({'decision':decision,'notes':['test']})}
        return {'choices':[{'message':message}]}
    monkeypatch.setattr(ai,'completion',complete)
    t=interview.create(uid,'gigachat')
    r=interview.update(uid,t['id'],0,intent,auto_prepare=True)
    assert r['status']=='queued' and r['terms']==TERMS and r['monitor'] is None
    assert r['interview']['consensus']['calls']==3
    for _ in range(12):
        if not rt.run_once():break
    r=rt.listing(uid)[0]
    assert r['status']==('ready' if decision=='ok' else 'needs_review')
    assert r['monitor'] is None and r['llm_review']['sha256']==rt.fingerprint(r['candidate'])
    assert any('verify_contract' in {f['name'] for f in p.get('functions',[])} for p in calls)
    if decision=='review':
        assert a('/api/account/agent-tasks/approve',{'id':t['id'],'seconds':60})[0]==409
    else:
        assert r['simulated'] and r['verified'] and r['critic']


@pytest.mark.parametrize('text,expected',[
    ('четырнадцать тысяч пятьсот',1450000),('четырнадцать тысяч',1400000),
    ('сто двадцать три тысячи четыреста пятьдесят шесть',12345600),
    ('две тысячи',200000),('14 тысяч 500',1450000),('14 500,75',1450075),
    ('пятьсот четырнадцать',51400),('один миллион две тысячи три',100200300),
    ('примерно четырнадцать тысяч',None),('пять тысяч или шесть тысяч',None),
    ('минус пять тысяч',None),('тысяча миллион',None),('десять двадцать',None),
])
def test_purchase_amount_words(text,expected):
    from ai_engine.purchase_dialogue import amount
    assert amount(text)==expected

@pytest.mark.parametrize('mode',['offline','gigachat'])
def test_purchase_words_no_repeated_amount(backend,monkeypatch,mode):
    a=client(backend);uid=a('/api/account/register',person('purchasewords'))[1]['user']['id']
    monkeypatch.setattr(ai,'configured',lambda:True)
    def unexpected(*args,**kwargs):pytest.fail('Clarification of bounded purchase must not need LLM')
    monkeypatch.setattr(ai,'chat',unexpected)
    t=interview.create(uid,mode);ident=t['id']
    r=interview.update(uid,ident,0,'а подготовь безопасном покупку ноутбука за четырнадцать тысяч пятьсот рублей',auto_prepare=True)
    assert r['purchase_draft']['amount']==1450000 and '14 500' in r['questions'][0] and 'дней' in r['questions'][0]
    r=interview.update(uid,ident,1,'на указана точная сумма покупки ноутбука',auto_prepare=True)
    assert r['purchase_draft']['amount']==1450000
    r=interview.update(uid,ident,2,'про на четырнадцать тысяч рублей за ноутбук',auto_prepare=True)
    assert r['purchase_draft']['amount']==1400000 and 'Обновил' in r['questions'][0]
    r=interview.update(uid,ident,3,'четырнадцать дней',auto_prepare=True)
    assert r['status']=='interviewing' and 'Подтверждаете' in r['questions'][0]
    assert not rt.run_once()
    r=interview.update(uid,ident,4,'Да',auto_prepare=True)
    assert r['status']=='queued' and r['terms']=={'kind':'delivery','amount':1400000,'deadline':14}
    assert r['monitor'] is None and r['interview']['purchase_confirmed']
    assert r['require_llm_review']==(mode=='gigachat')
    if mode=='offline':
        for _ in range(12):
            if not rt.run_once():break
        assert rt.listing(uid)[0]['status']=='ready'

def test_purchase_does_not_ignore_extra_conditions():
    from ai_engine.purchase_dialogue import step
    assert step([],'Купить ноутбук за 14500 рублей без возврата') is None
    assert step([],'Купить ноутбук за 14500 рублей или 15000 рублей') is None
    history=[{'user':'Купить ноутбук за 14500 рублей','questions':['Укажите срок']}]
    assert step(history,'14 дней, продавец подтверждает получение') is None
    draft,proposal,questions=step(history,'Да')
    assert proposal is None and 'deadline' not in draft

def test_purchase_recovers_old_dialogue():
    from ai_engine.purchase_dialogue import step
    history=[{'user':'а подготовь безопасном покупку ноутбука за четырнадцать тысяч пятьсот рублей','questions':['Укажите точную сумму в копейках.']},
             {'user':'на указана точная сумма покупки ноутбука','questions':['Уточните сумму.']}]
    draft,proposal,questions=step(history,'про на четырнадцать тысяч рублей за ноутбук')
    assert draft['amount']==1400000 and proposal is None and 'дней' in questions[0]


def test_purchase_corrects_rejected_confirmation_and_deadline():
    from ai_engine.purchase_dialogue import step
    history=[]
    for msg in ['Купить ноутбук за четырнадцать тысяч пятьсот рублей срок возврата 14 дней','Нет','0 дней','7 дней','Да']:
        result=step(history,msg)
        assert result is not None
        draft,proposal,questions=result
        history.append({'user':msg,'questions':questions,'proposal':proposal})
    assert proposal=={'kind':'delivery','amount':1450000,'deadline':7}
    assert not questions

def test_explicit_two_stage_confirmation_required(backend):
    a=client(backend)
    uid=a('/api/account/register',person('stagegate'))[1]['user']['id']
    status,t,_=a('/api/account/interview/start',{'mode':'offline','require_confirmation':True})
    assert status==201 and t['require_confirmation'] is True
    ident=t['id']
    status,t,_=a('/api/account/interview/message',{'id':ident,'revision':0,'terms':TERMS,'auto_prepare':True})
    assert status==200 and t['status']=='interviewing' and t['proposal']==TERMS
    assert not rt.run_once()
    assert a('/api/account/agent-tasks/approve',{'id':ident,'seconds':5})[0]==409
    assert a('/api/account/interview/confirm',{'id':ident,'revision':0})[0]==409
    assert a('/api/account/interview/confirm',{'id':ident,'revision':1})[0]==200
    for _ in range(12):
        if not rt.run_once():break
    task=rt.listing(uid)[0]
    assert task['status']=='ready' and task['verified'] and task['critic'] and task['simulated']
    assert task['candidate']==compose(**TERMS)
    assert rt.admission_ok(task)
    for flag in ('verified','critic','simulated'):
        assert not rt.admission_ok(dict(task,**{flag:False}))
    assert a('/api/account/agent-tasks/approve',{'id':ident,'seconds':5})[0]==200

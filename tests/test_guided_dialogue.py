import pytest
from ai_engine import ai, interview, guided_dialogue
from ai_engine import agent_runtime as rt
from test_accounts import backend, client, person

@pytest.mark.parametrize('message,expected',[
    ('1000 рублей',('amount',100000)),('1 234,56 ₽',('amount',123456)),
    ('100000 копеек',('amount',100000)),('2 недели',('deadline',14)),
    ('семь дней',('deadline',7)),('0 дней',('deadline',None)),
    ('1000',('amount',None)),('косарь',('amount',100000)),
    ('1000 рублей или 2000 рублей',('amount',None)),
    ('приёмка услуги',('kind','service')),
])
def test_exact_answer(message,expected):
    assert guided_dialogue.parse_answer(message,'missing_amount')==expected

def test_colloquial_interview_no_amount_loop(backend,monkeypatch):
    a=client(backend);uid=a('/api/account/register',person('guideduser'))[1]['user']['id']
    monkeypatch.setattr(ai,'configured',lambda:True)
    calls=[]
    def model(*args,**kwargs):
        calls.append(args)
        return {'questions':['Какая точная сумма в копейках?'],'consensus':{'reason':'missing_amount'}}
    monkeypatch.setattr(interview,'live_cycle',model)
    t=interview.create(uid,'gigachat');ident=t['id']
    t=interview.update(uid,ident,0,'Мы договорились с продавцом, он мне подгонит 3 овцы, а я ему косарь, чисто по устному',auto_prepare=True)
    t=interview.update(uid,ident,1,'1000 рублей',auto_prepare=True)
    assert t['guided_draft']=={'amount':100000}
    assert '1 000' in t['questions'][0] and 'Что должно произойти' in t['questions'][0]
    t=interview.update(uid,ident,2,'получение товара',auto_prepare=True)
    assert t['guided_draft']['kind']=='delivery' and 'дней' in t['questions'][0]
    t=interview.update(uid,ident,3,'7 дней',auto_prepare=True)
    assert 'Подтверждаете' in t['questions'][0] and t['status']=='interviewing'
    assert not rt.run_once()
    t=interview.update(uid,ident,4,'Да',auto_prepare=True)
    assert t['status']=='queued' and t['terms']=={'kind':'delivery','amount':100000,'deadline':7}
    assert t['monitor'] is None and t['require_llm_review'] and len(calls)==1

def test_guided_never_overrides_safety():
    state={'questions':['Какая сумма?'],'risk':'no_exit'}
    assert guided_dialogue.step(state,'1000 рублей',{'reason':'missing_amount'}) is None
    state.pop('risk')
    assert guided_dialogue.step(state,'1000 рублей',{'reason':'missing_amount','model_evidence':{'reviewer':{'reason':'no_exit'}}}) is None

def test_guided_confirmation_and_correction():
    state={'guided_draft':{'amount':100000,'kind':'delivery','deadline':7},'questions':['Какой срок?']}
    assert guided_dialogue.step(state,'Да',{})[1] is None
    fields,proposal,questions=guided_dialogue.step(state,'14 дней',{})
    assert fields['deadline']==14 and proposal is None
    state.update(guided_draft=fields,questions=questions)
    assert guided_dialogue.step(state,'Да',{})[1]==fields

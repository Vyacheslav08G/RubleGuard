import pytest
from ai_engine.insights import compare_scenarios

def payload(**kw):
    return dict(amount=1500000,a={'kind':'delivery','deadline':7},b={'kind':'conditional','deadline':14},**kw)

def test_comparison():
    r=compare_scenarios(payload()); a,b=r['variants']; assert r['recommendation']=='authority'; assert a['verified'] and b['verified']; assert b['actor']=='oracle'
    for v in [a,b]:
        assert v['outcomes']['success']['state']=='paid'; assert v['outcomes']['timeout']['state']=='refunded'; assert v['outcomes']['wrong_actor']['state']=='locked'
        assert all(sum(x['balances'].values())==1500000 for x in v['outcomes'].values())

def test_rejected():
    p=payload();p['a']['trap']='deadlock';r=compare_scenarios(p); assert r['recommendation']=='b_only';assert not r['variants'][0]['outcomes']

def test_invalid():
    p=payload();p['b']['deadline']=0
    with pytest.raises(ValueError):compare_scenarios(p)

def test_offline(monkeypatch):
    monkeypatch.delenv('GIGACHAT_CREDENTIALS',raising=False);monkeypatch.delenv('GIGACHAT_ACCESS_TOKEN',raising=False)
    assert compare_scenarios(payload(ai=True,language='en'))['ai']['mode']=='offline'

def test_ai_failure_preserves_comparison(monkeypatch):
    from ai_engine import insights
    monkeypatch.setattr(insights,'configured',lambda:True)
    def fail(*args,**kw):raise OSError('offline')
    monkeypatch.setattr(insights,'chat',fail)
    r=compare_scenarios(payload(ai=True))
    assert r['ai']['mode']=='error' and r['variants'][0]['verified']


@pytest.fixture
def model(monkeypatch):
    from unittest.mock import Mock
    from ai_engine import insights

    stub = Mock()
    monkeypatch.setattr(insights, 'configured', lambda: True)
    monkeypatch.setattr(insights, 'chat', stub)
    return stub


def test_russian_recommendation_by_default(model):
    reply = {'mode': 'gigachat', 'answer': 'В варианте A доставку подтверждает покупатель.'}
    model.return_value = reply
    assert compare_scenarios(payload(ai=True))['ai'] == reply
    prompt = model.call_args.args[0]
    assert 'по-русски' in model.call_args.kwargs['system']
    assert '7. Условие подтверждает покупатель' in prompt
    assert '14. Условие подтверждает доверенный источник' in prompt
    assert '15 000,00 ₽' in prompt
    assert 'По истечении срока без подтверждения — возврат покупателю' in prompt


@pytest.mark.parametrize('reply', [
    'The buyer confirms delivery before the deadline.',
    'Результаты проверки.\nThe buyer confirms delivery before the deadline.',
    'Результаты проверки.\n1. **Delivery Variant:**\nДоставку подтверждает покупатель.',
])
def test_foreign_prose_uses_local_simulation(model, reply):
    model.return_value = {'mode': 'gigachat', 'answer': reply}
    result = compare_scenarios(payload(ai=True, language='ru'))
    assert result['ai']['mode'] == 'offline'
    text = result['ai']['answer']
    assert reply not in text
    assert 'Срок в днях — 7' in text and 'Срок в днях — 14' in text
    assert 'При попытке подтверждения другой стороной — деньги остаются в резерве' in text
    assert result['recommendation'] == 'authority'
    model.assert_called_once()


def test_russian_advice_for_rejected_variant(model):
    model.return_value = {'mode': 'gigachat', 'answer': 'Only B passed.'}
    data = payload(ai=True)
    data['a']['trap'] = 'deadlock'
    result = compare_scenarios(data)
    a, b = result['ai']['answer'].split('Вариант B')
    assert 'Проверка отклонила контракт' in a and 'При подтверждении в срок' not in a
    assert 'Проверка пройдена' in b


def test_english_preference_is_respected(model):
    reply = {'mode': 'gigachat', 'answer': 'The buyer confirms delivery.'}
    model.return_value = reply
    assert compare_scenarios(payload(ai=True, language='en'))['ai'] == reply
    assert 'Answer in English' in model.call_args.kwargs['system']

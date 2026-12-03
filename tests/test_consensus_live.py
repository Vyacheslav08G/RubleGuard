import json
import pytest
from ai_engine import ai, consensus
from technical.engine import compose, verify

def mock_answers(monkeypatch, answers):
    calls=[]
    replies=iter(answers)
    monkeypatch.setattr(ai,'configured',lambda:True)
    def chat(prompt, **kwargs):
        calls.append((prompt,kwargs))
        return {'mode':'gigachat','answer':json.dumps(next(replies))}
    monkeypatch.setattr(ai,'chat',chat)
    return calls

def test_generation_uses_shared_consensus_and_requires_confirmation(monkeypatch):
    draft=compose('conditional',50000,9)
    calls=mock_answers(monkeypatch,[draft,{'action':'propose','kind':'service','amount':50000,'deadline':9},draft])
    result=ai.generate('Оракул подтверждает условие. Резерв 500 рублей на 9 дней.')
    assert result['proposal']==draft and verify(result['proposal'])['ok']
    assert result['consensus']['requires_confirmation'] and len(calls)==3
    assert calls[0][0]==calls[1][0]

def test_semantic_guard_does_not_call_model(monkeypatch):
    calls=mock_answers(monkeypatch,[])
    result=ai.generate('Возврат средств покупателю запрещен после срока.')
    assert 'proposal' not in result and result['consensus']['reason']=='no_exit'
    assert not calls

def test_invalid_or_disagreeing_models_never_approve(monkeypatch):
    calls=mock_answers(monkeypatch,[{}, {'action':'propose','kind':'service','amount':50000,'deadline':9},{}])
    result=ai.generate('Опишите сделку.')
    assert 'proposal' not in result and len(calls)==3

def test_transport_failure_is_not_an_offline_success(monkeypatch):
    monkeypatch.setattr(ai,'configured',lambda:True)
    monkeypatch.setattr(ai,'chat',lambda *a,**kw: {'mode':'offline','answer':'{}'})
    with pytest.raises(ValueError):
        ai.generate('Услуга 500 рублей, срок 9 дней.')

def test_benchmark_and_production_share_selector():
    import critic_stress
    assert critic_stress.choose is consensus.choose
    assert critic_stress.GENERATOR == consensus.GENERATOR

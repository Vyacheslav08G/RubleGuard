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


def test_observed_delivery_alias_is_evidence_not_a_valid_contract(monkeypatch):
    draft=compose('delivery',1250000,14)
    draft['rules'][0]['event']='buyer_accepted'
    review={'action':'propose','kind':'delivery','amount':1250000,'deadline':14}
    assert not verify(draft)['ok']
    calls=mock_answers(monkeypatch,[draft,review,draft])
    result=ai.generate('Поставка оборудования за 12500 рублей. Оплата после подтверждения получения покупателем. Если за 14 дней товар не получен, вернуть деньги.')
    assert result['proposal']==compose('delivery',1250000,14)
    assert result['consensus']['verified'] and result['consensus']['alias_evidence_count']==2
    assert result['consensus']['compiled_deterministically'] and len(calls)==3
    assert not verify(draft)['ok']


@pytest.mark.parametrize('defect',['actor','recipient','refund','amount','review'])
def test_alias_cannot_hide_other_defects(monkeypatch,defect):
    draft=compose('delivery',1250000,14)
    draft['rules'][0]['event']='buyer_accepted'
    review={'action':'propose','kind':'delivery','amount':1250000,'deadline':14}
    if defect=='actor': draft['rules'][0]['actor']='seller'
    elif defect=='recipient': draft['rules'][0]['recipient']='buyer'
    elif defect=='refund': draft['rules'].pop()
    elif defect=='amount': draft['amount']+=100
    else: review={}
    assert consensus.corroborated_alias_terms(draft,review) is None
    calls=mock_answers(monkeypatch,[draft,review,draft])
    result=ai.generate('Поставка товара за 12500 рублей. Срок 14 дней.')
    assert 'proposal' not in result and len(calls)==3


def test_compact_proposals_compile_canonical_rules(monkeypatch):
    terms={'action':'propose','kind':'milestone','amount':50000,'deadline':9}
    calls=mock_answers(monkeypatch,[terms,terms,terms])
    result=ai.generate('Оплата этапа работ, 500 рублей, срок 9 дней.')
    assert result['proposal']==compose('milestone',50000,9)
    assert result['consensus']['alias_evidence_count']==0
    assert result['consensus']['compiled_deterministically']
    assert 'Не создавай DSL' in calls[0][1]['system']
    assert 'Не создавай DSL' in calls[2][1]['system']

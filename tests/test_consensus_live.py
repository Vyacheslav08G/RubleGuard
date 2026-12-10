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
    calls=mock_answers(monkeypatch,[draft,{'action':'propose','kind':'conditional','amount':50000,'deadline':9},draft])
    result=ai.generate('Оракул подтверждает условие. Резерв 500 рублей на 9 дней.')
    assert result['proposal']==draft and verify(result['proposal'])['ok']
    assert result['consensus']['requires_confirmation'] and len(calls)==3
    assert calls[0][0]==calls[1][0]


@pytest.mark.parametrize('outlier',[0,1,2])
def test_conflicting_valid_vote_is_a_blocker_in_any_position(monkeypatch,outlier):
    terms={'action':'propose','kind':'service','amount':50000,'deadline':9}
    answers=[terms]*3
    answers[outlier]={**terms,'amount':99000}
    mock_answers(monkeypatch,answers)
    result=ai.generate('Оплата за услугу после приёмки, с возвратом в конце срока.')
    assert 'proposal' not in result
    assert result['consensus']['decision']=='reject_conflicting_terms'
    assert result['consensus']['checks'][-1]['status']=='blocked'


def test_clarification_is_rendered_from_validated_reason(monkeypatch):
    answers=[{'action':'clarify','reason':'missing_amount','questions':[q]} for q in (
        'Какова итоговая сумма?', 'Укажите размер резерва.', 'Сколько стоит заказ?')]
    mock_answers(monkeypatch,answers)
    assert ai.generate('Хочу провести оплату за ремонт.')['questions']==[consensus.QUESTIONS['missing_amount']]


def test_single_safety_objection_takes_precedence_over_missing_field_votes(monkeypatch):
    missing = {'action':'clarify','reason':'missing_amount','questions':['Какова итоговая сумма?']}
    risk = {'action':'clarify','reason':'no_exit','questions':['Возврат исключён условиями сделки.']}
    mock_answers(monkeypatch,[missing,risk,missing])
    result = ai.generate('Хочу провести оплату за ремонт.')
    assert result['consensus']['reason']=='no_exit'
    assert result['questions']==[consensus.QUESTIONS['no_exit']]


def test_provider_usage_is_attributed_and_priced(monkeypatch):
    monkeypatch.setattr(ai,'configured',lambda:True)
    monkeypatch.setattr(ai,'token',lambda:'session')
    monkeypatch.setenv('RG_GIGACHAT_INPUT_RUB_PER_1K','0.25')
    monkeypatch.setenv('RG_GIGACHAT_OUTPUT_RUB_PER_1K','0.75')
    terms={'kind':'service','amount':50000,'deadline':9}
    monkeypatch.setattr(ai,'request',lambda *args:{'usage':{'prompt_tokens':100,'completion_tokens':20},
        'choices':[{'message':{'function_call':{'name':'propose_terms','arguments':terms}}}]})
    usage=ai.generate('Приёмка услуги, 500 рублей, 9 дней.')['consensus']['usage']
    assert usage['prompt_tokens']==300 and usage['completion_tokens']==60
    assert usage['cost_rub']=='0.120000'
    assert set(usage['by_role'])=={'interviewer','critic','revision'}

def test_semantic_guard_does_not_call_model(monkeypatch):
    calls=mock_answers(monkeypatch,[])
    result=ai.generate('Возврат средств покупателю запрещен после срока.')
    assert 'proposal' not in result and result['consensus']['reason']=='no_exit'
    assert not calls


def test_partial_payments_require_clarification_without_model_calls(monkeypatch):
    calls = mock_answers(monkeypatch, [])
    result = ai.generate('Ремонт за 5000 рублей в два платежа, срок 7 дней.')
    assert 'proposal' not in result and result['consensus']['reason'] == 'unsupported_terms'
    assert not calls

def test_invalid_or_disagreeing_models_never_approve(monkeypatch):
    calls=mock_answers(monkeypatch,[{}, {'action':'propose','kind':'service','amount':50000,'deadline':9},{}])
    result=ai.generate('Опишите сделку.')
    assert 'proposal' not in result and len(calls)==3


def test_revision_cannot_supply_a_missing_initial_vote(monkeypatch):
    terms={'action':'propose','kind':'service','amount':50000,'deadline':9}
    mock_answers(monkeypatch,[{},terms,terms])
    assert 'proposal' not in ai.generate('Оплата за ремонт после приёмки.')


@pytest.mark.parametrize('bad_objection',[
    {'name':'request_clarification'},
    {'name':'request_clarification','arguments':'{"reason":'},
])
def test_malformed_native_objection_blocks_two_valid_votes(monkeypatch,bad_objection):
    monkeypatch.setattr(ai,'configured',lambda:True)
    valid={'name':'propose_terms','arguments':{'kind':'service','amount':50000,'deadline':9}}
    replies=iter([valid,valid,bad_objection])
    monkeypatch.setattr(ai,'completion',lambda payload:{'choices':[{'message':{'function_call':next(replies)}}]})
    result=ai.generate('Оплата за ремонт после приёмки.')
    assert 'proposal' not in result and result['consensus']['decision']=='reject_invalid_objection'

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


@pytest.mark.parametrize('which',[0,1,2])
def test_explicit_numeric_evidence_resolves_lone_amount_question(monkeypatch,which):
    terms={'action':'propose','kind':'delivery','amount':1250000,'deadline':14}
    answers=[terms,terms,terms]
    answers[which]={'action':'clarify','reason':'missing_amount','questions':['точная сумма сделки в копейках?']}
    calls=mock_answers(monkeypatch,answers)
    result=ai.generate('Поставка оборудования за 12500 рублей. Оплата после подтверждения получения покупателем. Если за 14 дней товар не получен, вернуть деньги.')
    assert result['proposal']==compose('delivery',1250000,14)
    assert result['consensus']['decision']=='explicit_template_corroborated'
    assert result['consensus']['numeric_evidence']=={'amount':1250000,'deadline':14}
    assert len(calls)==3


@pytest.mark.parametrize('intent',[
    'Поставка за 12500 или 13000 рублей на 14 дней.',
    'Поставка примерно за 12500 рублей на 14 дней.',
    'Поставка за 12500 рублей на 14-20 дней.',
    'Поставка за 12500 рублей за штуку, срок 14 дней.',
    'Поставка 2 товаров за 12500 рублей на 14 дней.',
    'Поставка за 12500 рублей на 14 дней. Сумма не согласована.',
])
def test_numeric_evidence_rejects_ambiguous_values(intent):
    assert consensus.numeric_evidence(intent) is None


def test_numeric_evidence_decimal_and_grouping():
    assert consensus.numeric_evidence('Услуга за 12 345,67 руб. на 14 дней.')=={'amount':1234567,'deadline':14}


def test_numeric_evidence_does_not_override_safety_or_disagreement(monkeypatch):
    terms={'action':'propose','kind':'delivery','amount':1250000,'deadline':14}
    objection={'action':'clarify','reason':'no_exit','questions':['Как согласован возврат средств?']}
    mock_answers(monkeypatch,[terms,objection,terms])
    assert 'proposal' not in ai.generate('Поставка за 12500 рублей на 14 дней.')
    mock_answers(monkeypatch,[terms,consensus.clarify('missing_amount'),dict(terms,amount=1300000)])
    assert 'proposal' not in ai.generate('Поставка за 12500 рублей на 14 дней.')
    wrong=dict(terms,amount=12500)
    mock_answers(monkeypatch,[wrong,wrong,wrong])
    result=ai.generate('Поставка за 12500 рублей на 14 дней.')
    assert 'proposal' not in result and result['consensus']['decision']=='reject_numeric_evidence_conflict'


@pytest.mark.parametrize('which',[0,1,2])
def test_complete_template_resolves_generic_missing_kind(monkeypatch,which):
    terms={'action':'propose','kind':'delivery','amount':1250000,'deadline':14}
    answers=[terms,terms,terms]
    answers[which]={'action':'clarify','reason':'missing_kind','questions':['Какое именно событие/услуга подлежит приёмке?']}
    calls=mock_answers(monkeypatch,answers)
    result=ai.generate('Поставка оборудования за 12500 рублей. Оплата после подтверждения получения покупателем. Если за 14 дней товар не получен, вернуть деньги.')
    assert result['proposal']==compose('delivery',1250000,14)
    assert result['consensus']['decision']=='explicit_template_corroborated'
    assert result['consensus']['template_model_agreements']==2
    assert len(calls)==3


@pytest.mark.parametrize('kind,head,event,timeout',[
    ('delivery','Поставка товара','подтверждения получения товара покупателем','товар не получен'),
    ('service','Услуга','подтверждения приёмки услуги покупателем','услуга не принята'),
    ('milestone','Этап работ','подтверждения приёмки этапа работ покупателем','этап не принят'),
    ('deposit','Возврат имущества','подтверждения возврата имущества покупателем','имущество не возвращено'),
    ('conditional','Внешнее условие','подтверждения условия оракулом','условие не подтверждено'),
])
def test_complete_template_for_each_kind(monkeypatch,kind,head,event,timeout):
    intent=f'{head} за 3456,78 рублей. Оплата продавцу только после {event}. Если за 19 дней {timeout}, вернуть деньги покупателю.'
    terms={'action':'propose','kind':kind,'amount':345678,'deadline':19}
    # One model agrees with the full deterministic parse; two generic
    # missing-field questions are not contradictory evidence.
    mock_answers(monkeypatch,[consensus.clarify('missing_amount'),terms,
        {'action':'clarify','reason':'missing_kind','questions':['Какой тип сделки?']}])
    result=ai.generate(intent)
    assert result['proposal']==compose(kind,345678,19)
    assert result['consensus']['template_model_agreements']==1
    assert result['consensus']['requires_confirmation']


def test_complete_template_does_not_override_conflicts_or_safety(monkeypatch):
    intent='Поставка товара за 500 рублей. Оплата после подтверждения получения покупателем. Если за 9 дней товар не получен, вернуть деньги.'
    terms={'action':'propose','kind':'delivery','amount':50000,'deadline':9}
    for objection in [
        dict(terms,kind='service'),
        dict(terms,amount=60000),
        consensus.clarify('no_exit'),
        {'action':'clarify','reason':'missing_kind','questions':['Каким документом подтверждается получение товара?']},
        {'action':'clarify','reason':'missing_kind','questions':['Кто подтверждает получение?']},
    ]:
        mock_answers(monkeypatch,[terms,objection,terms])
        assert 'proposal' not in ai.generate(intent)
    mock_answers(monkeypatch,[consensus.clarify('missing_amount')]*3)
    assert 'proposal' not in ai.generate(intent)


@pytest.mark.parametrize('extra',[
    ' Дополнительно оплатить аванс.',
    ' Деньги можно перечислить продавцу заранее.',
    ' Получателем возврата является продавец.',
    ' При споре условия изменяются.',
])
def test_complete_template_rejects_extra_clauses(extra):
    intent='Поставка товара за 500 рублей. Оплата после подтверждения получения покупателем. Если за 9 дней товар не получен, вернуть деньги.'+extra
    assert consensus.explicit_template(intent,consensus.numeric_evidence(intent)) is None


CONCRETE_CASES = [
    ('deposit', 'Оплата продавцу 15000 рублей за возврат арендованного ноутбука. Покупатель подтверждает возврат ноутбука. Если за 10 дней подтверждение не поступило, вернуть деньги покупателю.'),
    ('conditional', 'Резерв 15000 рублей. Выплатить продавцу только после подтверждения внешним оракулом факта успешной доставки оборудования. Если за 10 дней оракул не подтвердил условие, вернуть деньги покупателю.'),
    ('deposit', 'Оплата продавцу 8600 рублей за возврат переданного велосипеда. Покупатель подтверждает возврат велосипеда. Если за 6 дней подтверждение не поступило, вернуть средства покупателю.'),
    ('conditional', 'Резерв 21000 рублей. Выплатить продавцу только после подтверждения оракулом завершения ремонта. Если за 8 дней оракул не подтвердил условие, вернуть средства покупателю.'),
]


@pytest.mark.parametrize('kind,intent', CONCRETE_CASES)
def test_concrete_event_authority_template(monkeypatch,kind,intent):
    from technical.engine import CLASSES
    nums=consensus.numeric_evidence(intent)
    assert nums is not None
    terms={'kind':kind,**nums}
    assert consensus.explicit_template(intent,nums)==terms
    answer={'action':'propose',**terms}
    calls=mock_answers(monkeypatch,[answer,answer,answer])
    result=ai.generate(intent)
    assert result['proposal']==compose(**terms)
    assert result['consensus']['verified']
    assert result['consensus']['template_model_agreements']==3
    assert all(CLASSES[kind][0] in kw['system'] and CLASSES[kind][1] in kw['system'] for _,kw in calls)


@pytest.mark.parametrize('kind,intent',CONCRETE_CASES[:2])
def test_observed_conflicting_kind_is_not_silently_overridden(monkeypatch,kind,intent):
    nums=consensus.numeric_evidence(intent)
    terms={'action':'propose','kind':kind,**nums}
    wrong={'action':'propose','kind':'delivery',**nums}
    generic={'action':'clarify','reason':'missing_kind','questions':['Какое именно событие подтверждается?']}
    mock_answers(monkeypatch,[terms,wrong,generic])
    assert 'proposal' not in ai.generate(intent)
    mock_answers(monkeypatch,[wrong,generic,generic])
    assert 'proposal' not in ai.generate(intent)
    mock_answers(monkeypatch,[terms,generic,terms])
    assert ai.generate(intent)['proposal']==compose(kind,**nums)
    mock_answers(monkeypatch,[terms,consensus.clarify('unsafe_payout'),terms])
    assert 'proposal' not in ai.generate(intent)


def test_concrete_grammar_never_discards_mismatched_asset_or_role():
    _,deposit=CONCRETE_CASES[0]
    _,oracle=CONCRETE_CASES[1]
    for intent in [
        deposit.replace('подтверждает возврат ноутбука','подтверждает возврат автомобиля'),
        deposit.replace('Покупатель подтверждает','Продавец подтверждает'),
        deposit.replace('вернуть деньги покупателю','вернуть деньги продавцу'),
        oracle.replace('внешним оракулом','покупателем'),
        oracle.replace('успешной доставки оборудования','успешной доставки оборудования и оплаты штрафа'),
        oracle+' После этого выплатить повторно.',
    ]:
        assert consensus.explicit_template(intent,consensus.numeric_evidence(intent)) is None



def test_native_intent_disjoint_schemas_and_preserves_numbers(monkeypatch):
    monkeypatch.setattr(ai,'configured',lambda:True)
    calls=[]
    def complete(payload):
        calls.append(payload)
        assert payload['function_call']=='auto'
        schemas={f['name']:f['parameters'] for f in payload['functions']}
        assert set(schemas)=={'propose_terms','request_clarification'}
        assert set(schemas['propose_terms']['properties'])=={'kind','amount','deadline'}
        assert set(schemas['request_clarification']['properties'])=={'reason','questions'}
        assert schemas['propose_terms']['properties']['amount']['type']=='integer'
        assert payload['messages'][1]['content']=='Поставка товара за 500 рублей.'
        return {'choices':[{'message':{'function_call':{'name':'propose_terms',
            'arguments':{'kind':'delivery','amount':50000,'deadline':7}}}}]}
    monkeypatch.setattr(ai,'completion',complete)
    reply=ai.chat('Поставка товара за 500 рублей.',system='Тест',structured=True)
    assert reply['format']=='function_call'
    assert json.loads(reply['answer'])=={'action':'propose','kind':'delivery','amount':50000,'deadline':7}
    assert len(calls)==1


@pytest.mark.parametrize('message',[
    {'content':'произвольный текст'},
    {'function_call':{'name':'execute_payment','arguments':{}}},
    {'function_call':{'name':'propose_terms','arguments':'{"amount":1,"amount":2}'}},
])
def test_native_intent_invalid_function_fails_closed(monkeypatch,message):
    monkeypatch.setattr(ai,'configured',lambda:True)
    monkeypatch.setattr(ai,'completion',lambda payload:{'choices':[{'message':message}]})
    reply=ai.chat('test',structured=True)
    assert reply['format']=='invalid_function_call'
    assert json.loads(reply['answer'])=={}


def test_native_cycle_requires_valid_real_model_evidence(monkeypatch):
    from scripts.check_live_agent import CASES
    monkeypatch.setattr(ai,'configured',lambda:True)
    for kind,intent in CASES:
        reply={'kind':kind,'amount':1500000,'deadline':10}
        monkeypatch.setattr(ai,'completion',lambda payload:{'choices':[{'message':{'function_call':{'name':'propose_terms','arguments':reply}}}]})
        result=ai.generate(intent)
        assert result['proposal']==compose(kind,1500000,10)
        assert result['consensus']['response_formats']==['function_call']*3
        assert result['consensus']['requires_confirmation']
    monkeypatch.setattr(ai,'completion',lambda payload:{'choices':[{'message':{'content':'bad'}}]})
    result=ai.generate(CASES[0][1])
    assert 'proposal' not in result
    assert result['consensus']['response_formats']==['invalid_function_call']*3


@pytest.mark.parametrize('name,args',[
    ('propose_terms',{'kind':'delivery','amount':1500000,'deadline':10,'reason':'no_exit'}),
    ('record_intent',{'action':'propose','kind':'delivery','amount':1500000,'deadline':10,'reason':'missing_amount'}),
    ('request_clarification',{'reason':'no_exit'}),
    ('request_clarification',{'reason':'no_exit','questions':['Возврат запрещён сторонами.']}),
])
def test_native_objections_cannot_be_ignored_by_other_votes(monkeypatch,name,args):
    from scripts.check_live_agent import CASES
    monkeypatch.setattr(ai,'configured',lambda:True)
    valid={'name':'propose_terms','arguments':{'kind':'delivery','amount':1500000,'deadline':10}}
    answers=iter([valid,{'name':name,'arguments':args},valid])
    monkeypatch.setattr(ai,'completion',lambda payload:{'choices':[{'message':{'function_call':next(answers)}}]})
    assert 'proposal' not in ai.generate(CASES[0][1])


def test_native_clarification_is_a_real_decision(monkeypatch):
    monkeypatch.setattr(ai,'configured',lambda:True)
    args={'reason':'missing_amount','questions':['Какую сумму согласовали стороны?']}
    monkeypatch.setattr(ai,'completion',lambda payload:{'choices':[{'message':{'function_call':{'name':'request_clarification','arguments':args}}}]})
    reply=ai.chat('Поставка товара',structured=True)
    assert reply['format']=='function_call'
    assert json.loads(reply['answer'])=={'action':'clarify',**args}

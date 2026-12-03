"""Conservative slot filling after a missing-field question in live dialogue."""
import re
from ai_engine.purchase_dialogue import normalize, amount, integer, money, YES, NO
from technical.engine import valid_terms

UNSAFE={'circular','contradiction','no_exit','unsafe_payout'}
MISSING={'missing_amount','missing_deadline','missing_kind'}
LABELS={'delivery':'получения товара покупателем','service':'приёмки услуги покупателем',
        'milestone':'приёмки этапа работ покупателем','deposit':'возврата имущества, подтверждённого покупателем',
        'conditional':'подтверждения внешнего условия доверенным источником'}
KINDS={'поставка':'delivery','поставка товара':'delivery','покупка товара':'delivery','получение товара':'delivery',
       'после получения товара':'delivery','услуга':'service','приемка услуги':'service','после приемки услуги':'service',
       'этап работ':'milestone','приемка этапа':'milestone','приемка этапа работ':'milestone',
       'возврат имущества':'deposit','оплата за возврат имущества':'deposit',
       'внешнее условие':'conditional','подтверждение внешнего условия':'conditional'}

def safety_objection(meta):
    if not isinstance(meta,dict):return None
    if meta.get('reason') in UNSAFE:return meta['reason']
    for value in (meta.get('model_evidence') or {}).values():
        if isinstance(value,dict) and value.get('reason') in UNSAFE:return value['reason']
    return None

def question_field(questions):
    if not isinstance(questions,list) or len(questions)!=1:return None
    text=normalize(questions[0])
    flags=[key for key,pattern in [
        ('missing_amount',r'сумм|копе|рубл|стоим|цен'),
        ('missing_deadline',r'срок|дедлайн|дней|суток'),
        ('missing_kind',r'тип|вид сделки|предмет|событие|кто подтверждает|условие выплаты')
    ] if re.search(pattern,text)]
    if len(flags)!=1 or re.search(r'противореч|блокиров|запрещ|без возврата|без подтверждения|опасн|цикл',text):return None
    return flags[0]

def parse_answer(message,expected=None):
    text=normalize(message)
    prefix=r'(?:(?:нет|точнее|исправь сумму|новая сумма|сумма|цена|стоимость|на|за)[: ,]+)?'
    match=re.fullmatch(prefix+r'(.+?)\s*(?:рублей|рубля|рубль|руб\.?|₽)',text)
    if match:return 'amount',amount(match[1])
    match=re.fullmatch(prefix+r'([0-9]{1,14})\s+копе(?:ек|йки|йка)',text)
    if match:
        val=int(match[1])
        return 'amount',val if 1<=val<=100_000_000_000_000 else None
    if expected=='missing_amount' and re.fullmatch(r'[0-9]{1,12}(?:[.,][0-9]{1,2})?',text):return 'amount',None
    if expected=='missing_amount' and text in {'косарь','косарик','тысяча','одна тысяча'}:return 'amount',100000
    match=re.fullmatch(r'(?:(?:срок(?: возврата)?|возврат через|через|за)[: ]+)?(.+?)\s+(день|дня|дней|суток|неделя|недели|недель)',text)
    if match:
        val=integer(match[1])
        if val is not None and match[2].startswith('недел'):val*=7
        return 'deadline',val if val is not None and 1<=val<=365 else None
    if text in KINDS:return 'kind',KINDS[text]
    return None

def recap(fields):
    items=[]
    if 'amount' in fields:items.append('сумма '+money(fields['amount']))
    if 'deadline' in fields:items.append('срок '+str(fields['deadline'])+' дн.')
    if 'kind' in fields:items.append('выплата после '+LABELS[fields['kind']])
    return 'Уже понял: '+ '; '.join(items)+'. ' if items else ''

def confirmation(fields):
    return (recap(fields)+'Предлагаю стандартную учебную модель: деньги в резерве; выплата продавцу только после '
            +LABELS[fields['kind']]+' до срока; иначе полный возврат покупателю. '
            'Остальные особенности исходной договорённости в эту модель не входят. '
            'Подтверждаете именно эти условия? Ответьте «Да» или укажите изменение.')

def next_question(fields):
    prefix=recap(fields)
    if 'amount' not in fields:return prefix+'Какая общая сумма сделки в рублях? Например, 1000 рублей.'
    if 'kind' not in fields:return prefix+'Что должно произойти перед выплатой? Ответьте: «получение товара», «приёмка услуги», «приёмка этапа работ», «возврат имущества» или «внешнее условие».'
    if 'deadline' not in fields:return prefix+'Через сколько дней вернуть деньги покупателю, если условие не выполнено? Например, 7 дней.'
    return confirmation(fields)

def step(state,message,previous_meta):
    if state.get('risk') or safety_objection(previous_meta):return None
    saved=state.get('guided_draft')
    fields=dict(saved) if isinstance(saved,dict) else {}
    expected=previous_meta.get('reason') if isinstance(previous_meta,dict) else None
    if expected not in MISSING:expected=question_field(state.get('questions'))
    if saved is not None:
        expected=next(('missing_'+k for k in ('amount','kind','deadline') if k not in fields),None)
    elif expected not in MISSING:return None
    text=normalize(message)
    if saved is not None and text in YES:
        if valid_terms(fields) and confirmation(fields) in state.get('questions',[]):return fields,dict(fields),[]
        return fields,None,[next_question(fields)]
    if saved is not None and text in NO:return fields,None,['Что изменить? Укажите новую сумму в рублях, срок в днях или условие выплаты.']
    parsed=parse_answer(message,expected)
    if parsed is None:return None
    key,value=parsed
    if value is None:
        question='Укажите сумму с единицей: например, 1000 рублей или 100000 копеек.' if key=='amount' else 'Укажите срок от 1 до 365 дней.'
        return fields,None,[recap(fields)+question]
    fields[key]=value
    return fields,None,[next_question(fields)]

"""Compare two sandbox scenarios using the real deterministic engine."""
import json
import re

from technical.engine import compose, verify, execute, CLASSES, balances
from ai_engine.ai import configured, chat


RU_SYSTEM = (
    'Ты объясняешь результаты учебного эмулятора контрактов. Пиши весь ответ по-русски, '
    'включая заголовки и вывод. Сравни сроки и тех, кто подтверждает условие. '
    'Опирайся только на приведённые результаты. Попытка подтверждения чужой стороной '
    'сама по себе не означает бессрочную блокировку. Не предлагай исполнять отклонённый '
    'контракт. Не придумывай вероятности, экономию или одобрение регулятора. '
    'Не изменяй и не исполняй контракты.'
)
EN_SYSTEM = (
    'Answer in English. You are a sandbox contract analyst. Compare only the supplied '
    'measured results. Explain trade-offs in deadlines and confirmation authority. '
    'A wrong actor leaving funds in escrow does not by itself mean permanent lockout. '
    'Never recommend a rejected contract for execution. Do not invent probabilities, '
    'financial savings, or regulatory approval. Never execute or modify a contract.'
)
SCENARIOS_RU = {'delivery': 'поставка', 'conditional': 'внешнее условие',
                'service': 'услуги', 'milestone': 'этап работ', 'deposit': 'залог'}
STATES_RU = {'paid': 'выплата продавцу', 'refunded': 'возврат покупателю',
             'locked': 'деньги остаются в резерве'}


def describe_variant_ru(letter, variant):
    who = {'buyer': 'покупатель', 'oracle': 'доверенный источник'}[variant['actor']]
    summary = (f"Вариант {letter} ({SCENARIOS_RU[variant['kind']]}). "
               f"Срок в днях — {variant['deadline']}. Условие подтверждает {who}.")
    if not variant['verified']:
        return summary + ' Проверка отклонила контракт. ' + '. '.join(variant['errors'])
    outcomes = variant['outcomes']
    observations = (('При подтверждении в срок', 'success'),
                    ('По истечении срока без подтверждения', 'timeout'),
                    ('При попытке подтверждения другой стороной', 'wrong_actor'))
    return summary + ' Проверка пройдена. ' + ' '.join(
        f"{label} — {STATES_RU[outcomes[key]['state']]}." for label, key in observations
    )


def is_russian_prose(answer):
    # Check individual phrases so an English paragraph under a Russian heading is caught.
    prose = re.sub(r'\b(?:GigaChat|DSL|MCP|API|A|B|wrong_actor)\b', '', answer,
                   flags=re.IGNORECASE)
    if not re.search('[А-Яа-яЁё]', prose):
        return False
    for phrase in re.split(r'[.!?;:\n]+', prose):
        if len(re.findall('[A-Za-z]', phrase)) > len(re.findall('[А-Яа-яЁё]', phrase)):
            return False
    return True


def comparison_advice(result, lang):
    if lang == 'en':
        return chat(json.dumps(result, ensure_ascii=False), system=EN_SYSTEM)
    variants = result['variants']
    descriptions = (describe_variant_ru(letter, variant)
                    for letter, variant in zip(('A', 'B'), variants))
    rubles, kopecks = divmod(variants[0]['amount'], 100)
    amount = f'{rubles:,}'.replace(',', ' ') + f',{kopecks:02d} ₽'
    facts = f'Сумма каждого варианта — {amount}.\n\n' + '\n\n'.join(descriptions)
    reply = chat('Объясни по-русски, чем различаются эти варианты.\n\n' + facts,
                 system=RU_SYSTEM)
    if is_russian_prose(reply['answer']):
        return reply
    return {'mode': 'offline', 'answer': 'Модель не ответила по-русски. '
            'Вот результаты эмулятора.\n\n' + facts}


def evaluate_variant(amount, spec):
    c = compose(spec['kind'], amount, spec['deadline'], spec.get('trap'))
    verdict = verify(c)
    event, actor = CLASSES[c['kind']]
    outcomes = {}
    if verdict['ok']:
        for label, ev, who, day in [
            ('success', event, actor, c['deadline'] - 1),
            ('timeout', 'timeout', 'clock', c['deadline']),
            ('wrong_actor', event, 'seller', 0),
        ]:
            state = execute(c, 'locked', ev, who, day)
            outcomes[label] = {'state': state, 'balances': balances(c, state)}
    return {
        'kind': c['kind'],
        'deadline': c['deadline'],
        'amount': amount,
        'actor': actor,
        'event': event,
        'verified': verdict['ok'],
        'errors': verdict['errors'],
        'outcomes': outcomes,
    }


def compare_scenarios(data):
    amount = data['amount']
    lang = data.get('language', 'ru')
    variants = [evaluate_variant(amount, data[key]) for key in ('a', 'b')]
    a,b = variants
    if a['verified'] != b['verified']:
        code = 'a_only' if a['verified'] else 'b_only'
    elif not a['verified']:
        code = 'neither'
    elif a['actor'] != b['actor']:
        code = 'authority'
    elif a['deadline'] != b['deadline']:
        code = 'deadline'
    else:
        code = 'equivalent'
    result = {'variants':variants,'recommendation':code,'mode':'deterministic'}
    if data.get('ai') is True:
        if not configured():
            result['ai']={'mode':'offline','answer': 'API key is not configured. Use the deterministic comparison.' if lang=='en' else 'API-ключ не настроен. Используйте детерминированное сравнение.'}
        else:
            try:
                result['ai'] = comparison_advice(result, lang)
            except (OSError, ValueError, KeyError, TypeError):
                result['ai']={'mode':'error','answer':'Could not obtain GigaChat advice. The deterministic comparison is available.' if lang=='en' else 'Не удалось получить рекомендацию GigaChat. Детерминированное сравнение доступно.'}
    return result

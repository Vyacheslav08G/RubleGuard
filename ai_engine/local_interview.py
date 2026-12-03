"""Parse a small, explicit grammar for the offline interview. No inferred defaults."""
import re
from decimal import Decimal

from technical.engine import valid_terms
from ai_engine.deal_risks import assess_risk, QUESTIONS

KINDS = {'поставка': 'delivery', 'услуга': 'service', 'этап работ': 'milestone',
         'оплата за возврат имущества': 'deposit', 'внешнее условие': 'conditional'}
DAYS = r'(?:возврат через )?(?P<days>[0-9]{1,3}) (?:день|дня|дней)'
AMOUNT = r'(?P<amount>(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]+)(?:[.,][0-9]{1,2})?)'
DEAL = re.compile(r'(?P<kind>' + '|'.join(KINDS) + r') на ' + AMOUNT
                  + r' *(?:рублей|рубля|рубль|руб\.?|₽)(?:[,.;]? ' + DAYS + r')?')
CONDITIONS = {'получения товара':'delivery', 'приемки услуги':'service', 'приемки этапа':'milestone',
              'возврата имущества':'deposit', 'подтверждения внешнего условия':'conditional'}
TRANSFER = re.compile(r'перечислить ' + AMOUNT + r' *(?:рублей|рубля|рубль|руб\.?|₽) после (?P<condition>' +
                      '|'.join(CONDITIONS) + r')(?:[,.;]? ' + DAYS + r')?')
EXAMPLE = 'Напишите, например, «Поставка на 150 000 рублей» или укажите условия в форме ниже.'


def interpret(message, previous):
    text = ' '.join(message.casefold().split()).rstrip('.')
    match = DEAL.fullmatch(text) or TRANSFER.fullmatch(text.replace('ё','е'))
    if match:
        amount = Decimal(match['amount'].replace(' ', '').replace(',', '.'))
        kind = KINDS[match['kind']] if 'kind' in match.groupdict() else CONDITIONS[match['condition']]
        fields = {'kind': kind, 'amount': int(amount * 100)}
    else:
        match = re.fullmatch(DAYS, text)
        if not match or not previous:
            return {}, None, [EXAMPLE]
        fields = dict(previous)
    if not 1 <= fields['amount'] <= 100_000_000_000_000:
        return {}, None, ['Укажите положительную сумму до 1 трлн рублей с точностью до копейки.']
    if not match['days']:
        return fields, None, ['Через сколько дней вернуть деньги покупателю? Например, «7 дней».']
    terms = {**fields, 'deadline': int(match['days'])}
    if not valid_terms(terms):
        return fields, None, ['Укажите срок возврата от 1 до 365 дней.']
    return fields, terms, []


def screen_turn(message, previous=None, unresolved=None, *, offline=True):
    """Use the same clarification decision for the first turn, follow-ups and G1 evaluation.

    Return None only when the live interviewer should continue with the model.
    """
    risk = assess_risk(message)
    if risk:
        return {}, None, [QUESTIONS[risk]], risk
    if not offline and not unresolved:
        return None
    fields, proposal, questions = interpret(message, None if unresolved else previous)
    if unresolved and proposal is None:
        return {}, None, [QUESTIONS[unresolved],
                          'Опишите исправленную сделку полностью или явно замените прежние условия в ручной форме.'], unresolved
    return fields, proposal, questions, None

"""Parse a small, explicit grammar for the offline interview. No inferred defaults."""
import re
from decimal import Decimal

from ai_engine import document_evidence, nl_parser
from ai_engine.nl_parser import (classify_deal_v2, detect_explicit_v1_kind, extract_amounts_kopecks,
                                 extract_deadline_days, parse_nl_deal, unsupported_v1_payout)
from technical.engine import valid_terms

KINDS = {'поставка': 'delivery', 'услуга': 'service', 'этап работ': 'milestone',
         'оплата за возврат имущества': 'deposit', 'внешнее условие': 'conditional'}
DAYS = r'(?:возврат через )?(?P<days>[0-9]{1,3}) (?:день|дня|дней|суток)'
AMOUNT = r'(?P<amount>(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]+)(?:[.,][0-9]{1,2})?)'
DEAL = re.compile(r'(?P<kind>' + '|'.join(KINDS) + r') на ' + AMOUNT
                  + r' *(?:рублей|рубля|рубль|руб\.?|₽)(?:[,.;]? ' + DAYS + r')?')
CONDITIONS = {'получения товара':'delivery', 'приемки услуги':'service', 'приемки этапа':'milestone',
              'возврата имущества':'deposit', 'подтверждения внешнего условия':'conditional'}
TRANSFER = re.compile(r'перечислить ' + AMOUNT + r' *(?:рублей|рубля|рубль|руб\.?|₽) после (?P<condition>' +
                      '|'.join(CONDITIONS) + r')(?:[,.;]? ' + DAYS + r')?')
EXAMPLE = 'Напишите, например, «Ноутбук 45 000 ₽, возврат 7 дней» или укажите условия в форме ниже.'


def interpret(message, previous):
    text = ' '.join(message.casefold().split()).rstrip('.')
    if error := unsupported_v1_payout(text):
        return {}, None, [error]
    match = DEAL.fullmatch(text) or TRANSFER.fullmatch(text.replace('ё','е'))
    if match:
        amount = Decimal(match['amount'].replace(' ', '').replace(',', '.'))
        kind = KINDS[match['kind']] if 'kind' in match.groupdict() else CONDITIONS[match['condition']]
        fields = {'kind': kind, 'amount': int(amount * 100)}
        deadline = int(match['days']) if match['days'] else None
        if deadline is not None:
            fields['deadline'] = deadline
    elif previous and (match := re.fullmatch(DAYS, text)):
        fields = dict(previous)
        deadline = int(match['days'])
        fields['deadline'] = deadline
    else:
        if re.search(r'\b(?:или|либо)\b|\d\s*[-–—]\s*\d', text):
            return {}, None, ['Укажите один вариант сделки с точной суммой и сроком возврата.']
        parsed = parse_nl_deal(message)
        if parsed['traps']:
            return {}, None, [EXAMPLE]
        # A single service in v1 is distinct from staged work in v2.
        kind = detect_explicit_v1_kind(text)
        fields = dict(previous or {})
        # The generic parser defaults an amount + deadline to delivery.
        if not kind and classify_deal_v2(text):
            kind = parsed['kind_v1']
        if kind:
            if fields.get('kind') and fields['kind'] != kind:
                fields = {}
            fields['kind'] = kind
            if parsed['kind_v2'] and kind == parsed['kind_v1']:
                fields['kind_v2'] = parsed['kind_v2']
        norm_text = nl_parser._norm(text)
        extracted = extract_amounts_kopecks(norm_text)
        amounts_list = [v for _, _, v in extracted]
        stage_vals = []
        non_stage_vals = []
        prev_end = 0
        for start, end, val in extracted:
            if document_evidence._STAGE_LINE_RE.search(norm_text, prev_end, start):
                stage_vals.append(val)
            else:
                non_stage_vals.append(val)
            prev_end = end
        if len(stage_vals) >= 2 and (
            not non_stage_vals or (len(set(non_stage_vals)) == 1 and non_stage_vals[0] == sum(stage_vals))
        ):
            fields['amount'] = sum(stage_vals)
        elif len(amounts_list) == 1 and parsed['amount']:
            fields['amount'] = parsed['amount']
        elif len(amounts_list) >= 2 and len(set(amounts_list)) == 1 and re.search(r'\bитого\b', norm_text):
            fields['amount'] = amounts_list[0]
        elif amounts_list or re.search(r'₽|\bруб\w*\b', text):
            fields.pop('amount', None)
        if not fields:
            return {}, None, [EXAMPLE]
        # A cancellation clause alone does not specify a refund deadline.
        extracted_deadline = extract_deadline_days(text)
        if extracted_deadline is not None:
            fields['deadline'] = extracted_deadline
        elif re.search(r'\b[0-9]{1,4}\s+(?:день|дня|дней|суток|час\w*|недел\w*|месяц\w*)\b', text):
            fields.pop('deadline', None)
        deadline = fields.get('deadline')
    if 'amount' not in fields:
        return fields, None, ['Укажите точную сумму сделки в рублях (например, 45 000 рублей).']
    if 'kind' not in fields:
        return fields, None, ['Уточните предмет сделки (товар, услуга, этап, аренда или внешнее условие).']
    if not 1 <= fields['amount'] <= 100_000_000_000_000:
        return {}, None, ['Укажите положительную сумму до 1 трлн рублей с точностью до копейки.']
    if deadline is None:
        return fields, None, ['Через сколько дней вернуть деньги покупателю? Например, «7 дней».']
    terms = {'kind': fields['kind'], 'amount': fields['amount'], 'deadline': deadline}
    if not valid_terms(terms):
        fields.pop('deadline', None)
        return fields, None, ['Укажите срок возврата от 1 до 365 дней.']
    return fields, terms, []

"""Recognize explicit conflicts with the supported Russian payment model before generation."""
import re
from technical.engine import ClarificationRequired

QUESTIONS = {
    'circular': 'Что стороны готовы сделать первым? Для выплаты нужно подтверждение исполнения, а по этим условиям исполнение ждёт выплаты.',
    'contradiction': 'Условия требуют несовместимых действий. Какое одно правило стороны выбирают для этого события?',
    'no_exit': 'Чем подтверждается встречное исполнение и в какой срок покупатель получит возврат, если его не будет?',
}

# Order matters: an explicit conflict takes precedence over either half of it.
EVIDENCE = r'(?:при[её]мк\w*|подтверждени\w*|поставк\w*|передач\w*|проверки|результат\w*)'
MONEY = r'(?:оплат\w*|выплат\w*|расч[её]т\w*|плат[её]ж\w*|перевод\w*|поступлени\w* денег)'
FULFIL = r'(?:отгруз\w*|отправ\w*|постав\w*|окаж\w*|начн\w*|выполн\w*|верн\w*|переда\w*|подтвер\w*|зафиксир\w*|подпи[сш]\w*|при[её]мк\w*)'
CYCLE = re.compile(FULFIL + r'[^.;!?]{0,62}?(?:только |лишь )?после\s+(?:полной |получения )?' + MONEY)
IMPOSSIBLE_REFUND = re.compile(r'(?:без (?:права на )?возврат[а]?|возврат\w* (?:запрещ\w*|невозмож\w*|не (?:предусмотр\w*|допуска\w*))|не возвращать|навсегда в резерве|бессрочн\w* в резерве)')
EARLY_PAYOUT = re.compile(r'(?:оплат\w*|перечисл\w*|выплат\w*|перевест\w*)[^.;!?]{0,58}?(?:без\s+' + EVIDENCE + r'|даже если [^.;!?]{0,30}не |независимо от\s+' + EVIDENCE + r')')
BEFORE_DEADLINE = re.compile(r'^\s+до (?:срока|дедлайна|истечения срока)\b')
MUST_PAY = re.compile(r'(?:обязател\w*\s+(?:оплат\w*|выплат\w*|перечисл\w*|перевес\w*)|(?:оплата|выплата|плат[её]ж) обязател\w*)')
MUST_NOT_PAY = re.compile(r'(?:не (?:платить|выплачивать|перечислять)|(?:оплата|выплата|плат[её]ж) запрещ\w*|запрещ\w* (?:платить|перечисл\w*|выплач\w*))')


# Inspect each instruction independently: a prohibition does not negate the next instruction.
INSTRUCTIONS = re.compile(r'[.;!?]+|,?\s+но\s+|,?\s+а\s+')
UNTIL_PAID = re.compile(r'\bне\s+' + FULFIL + r'[^.;!?]{0,60}\bпока не (?:поступит |получит )?' + MONEY)
PAYOUT_VERB = r'(?:перечисл(?:ить|ять)|выплатить|выплачивать|перевести|переводить|оплатить|оплачивать|платить)'
NEGATED_EARLY = re.compile(r'\b(?:не|нельзя|запрещено|не следует)\s+' + PAYOUT_VERB + r'\b')
UNCONDITIONALLY = re.compile(r'\bбез ' + EVIDENCE + r'[^.;!?]{0,60}?\b' + PAYOUT_VERB + r'\b')
SAME_EVENT = re.compile(r'\b(?:той же|том же|тот же|те же)\b')


def condition(clause, instruction):
    before = clause[:instruction.start()].strip(' ,')
    after = clause[instruction.end():].strip(' ,')
    match = re.search(r'\b(?:при|после|если|до|без) .+', before) or re.match(r'(?:при|после|если|до|без) .+', after)
    if not match:
        return None
    phrase = match[0]
    if phrase in ('если акт подписан', 'при подписанном акте'):
        return 'подписанный акт'
    return phrase


def assess_risk(message):
    text = ' '.join(message.casefold().replace('ё', 'е').split())
    clauses = [part.strip() for part in INSTRUCTIONS.split(text) if part.strip()]
    required = set()
    forbidden = set()
    for part in clauses:
        pay, prohibit = MUST_PAY.search(part), MUST_NOT_PAY.search(part)
        if pay and prohibit:
            first, second = sorted((pay, prohibit), key=lambda m: m.start())
            separator = re.search(r',|\bи\b', part[first.end():second.start()])
            if not separator:
                return 'contradiction'
            # Evaluate the trigger of each directive in its own clause.
            left = part[:first.end() + separator.start()]
            right = part[first.end() + separator.end():]
            for clause in (left, right):
                required_match = MUST_PAY.search(clause)
                if required_match:
                    required.add(condition(clause, required_match))
                else:
                    forbidden.add(condition(clause, MUST_NOT_PAY.search(clause)))
        elif pay:
            required.add(condition(part, pay))
        elif prohibit:
            forbidden.add(condition(part, prohibit))
    if required and forbidden and (SAME_EVENT.search(text) or None in required or None in forbidden or required & forbidden):
        return 'contradiction'
    if CYCLE.search(text) or UNTIL_PAID.search(text):
        return 'circular'
    for part in clauses:
        if any(not BEFORE_DEADLINE.match(part[m.end():]) for m in IMPOSSIBLE_REFUND.finditer(part)):
            return 'no_exit'
        affirmative = NEGATED_EARLY.sub('', part)
        if EARLY_PAYOUT.search(affirmative) or UNCONDITIONALLY.search(affirmative):
            return 'no_exit'
    return None


def require_compatible_intent(intent):
    if not isinstance(intent, str) or len(intent) > 8000:
        raise ValueError('Введите описание до 8000 символов.')
    risk = assess_risk(intent)
    if risk:
        raise ClarificationRequired(QUESTIONS[risk])

"""Recognize explicit conflicts with the supported Russian payment model before generation."""
import re

QUESTIONS = {
    'circular': 'Что стороны готовы сделать первым? Для выплаты нужно подтверждение исполнения, а по этим условиям исполнение ждёт выплаты.',
    'contradiction': 'Условия требуют несовместимых действий. Какое одно правило стороны выбирают для этого события?',
    'no_exit': 'Опасные условия: деньги могут уйти продавцу без подтверждения или зависнуть навсегда. Укажите, чем подтверждается получение товара или услуги и через сколько дней вернуть деньги, если сделки не будет.',
}

# Order matters: an explicit conflict takes precedence over either half of it.
EVIDENCE = r'(?:при[её]мк\w*|подтверждени\w*|поставк\w*|передач\w*|проверки|результат\w*)'
MONEY = r'(?:оплат\w*|выплат\w*|расч[её]т\w*|плат[её]ж\w*|перевод\w*|поступлени\w* денег)'
FULFIL = r'(?:отгруз\w*|отправ\w*|постав\w*|окаж\w*|начн\w*|выполн\w*|верн\w*|переда\w*|подтвер\w*|зафиксир\w*|подпи[сш]\w*|при[её]мк\w*)'
CYCLE = re.compile(FULFIL + r'[^.;!?]{0,62}?(?:только |лишь )?после\s+(?:полной |получения )?' + MONEY)
IMPOSSIBLE_REFUND = re.compile(r'(?:без (?:права на )?возврат[а]?|возврат\w* (?:запрещ\w*|невозмож\w*|не (?:предусмотр\w*|допуска\w*))|не возвращать|навсегда в резерве|бессрочн\w* в резерве)')
EARLY_PAYOUT = re.compile(r'(?:оплат\w*|перечисл\w*|выплат\w*|перевест\w*)[^.;!?]{0,58}?(?:без\s+' + EVIDENCE + r'|даже если [^.;!?]{0,30}не |независимо от\s+' + EVIDENCE + r')')
UPFRONT_PREPAY = re.compile(
    r'(?:(?:полн\w*|вс[юе]|100\s*%)\s+предоплат\w*|'
    r'(?:перевест\w*|перечислит\w*|оплат\w*|отправ\w*)\s+(?:вс[юе]\s+)?'
    r'(?:предоплат\w*|сумм\w*|деньг\w*)\s+(?:сразу|впер[её]д|до\s+(?:отправк\w*|получен\w*|поставк\w*|при[её]мк\w*)))'
)
NEGATED_EARLY = re.compile(r'\bне\s+(?:выплачивать|переводить|перечислять|платить|оплачивать|отправлять)\b[^.;!?]*')
MUST_PAY = re.compile(r'(?:обязател\w*\s+(?:оплат\w*|выплат\w*|перечисл\w*|перевес\w*)|(?:оплата|выплата|плат[её]ж) обязател\w*)')
MUST_NOT_PAY = re.compile(r'(?:не (?:платить|выплачивать|перечислять)|(?:оплата|выплата|плат[её]ж) запрещ\w*|запрещ\w* (?:платить|перечисл\w*|выплач\w*))')


def assess_risk(message):
    text = ' '.join(message.casefold().replace('ё', 'е').split())
    # A prohibition under a different condition (for example after expiry) is consistent.
    same_outcome = re.search(r'той же|том же|тот же|те же|при подписанном акте', text)
    clauses = [part for part in re.split(r'[.;,]|\bно\b', text) if part.strip()]
    one_clause = any(MUST_PAY.search(part) and MUST_NOT_PAY.search(part) and
                     not re.search(r'просроч|если не |без приёмки|без приемки|до приемки|без подтверждения', part)
                     for part in clauses)
    if MUST_PAY.search(text) and MUST_NOT_PAY.search(text) and (same_outcome or one_clause):
        return 'contradiction'
    if CYCLE.search(text):
        return 'circular'
    cleaned = NEGATED_EARLY.sub('', text)
    if IMPOSSIBLE_REFUND.search(text) or EARLY_PAYOUT.search(cleaned) or UPFRONT_PREPAY.search(cleaned):
        return 'no_exit'
    return None

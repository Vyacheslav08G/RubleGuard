"""Recognize explicit conflicts with the supported Russian payment model before generation."""
import re

QUESTIONS = {
    'circular': 'Что стороны готовы сделать первым? Для выплаты нужно подтверждение исполнения, а по этим условиям исполнение ждёт выплаты.',
    'contradiction': 'Условия требуют несовместимых действий. Какое одно правило стороны выбирают для этого события?',
    'no_exit': 'Опасные условия: деньги могут уйти продавцу без подтверждения или зависнуть навсегда. Укажите, чем подтверждается получение товара или услуги и через сколько дней вернуть деньги, если сделки не будет.',
    'unsafe_payout': 'Опасные условия: продавец не может получать деньги без подтверждения исполнения или согласованного внешнего условия.',
}

# Order matters: an explicit conflict takes precedence over either half of it.
EVIDENCE = r'(?:при[её]мк\w*|подтверждени\w*|поставк\w*|передач\w*|проверки|результат\w*)'
MONEY = r'(?:оплат\w*|выплат\w*|расч[её]т\w*|плат[её]ж\w*|перевод\w*|поступлени\w* денег)'
FULFIL = r'(?:отгруз\w*|отправ\w*|постав\w*|окаж\w*|начн\w*|выполн\w*|верн\w*|переда\w*\b(?!\s+(?:чек|квитанц\w*|накладн\w*|гарантийн\w*|талон\w*|копи\w*))|подтвер\w*|зафиксир\w*|подпи[сш]\w*|при[её]мк\w*)'
CYCLE = re.compile(FULFIL + r'[^.;!?]{0,62}?(?:только |лишь )?после\s+(?:полной |получения )?' + MONEY)
IMPOSSIBLE_REFUND = re.compile(r'(?:без (?:права на )?возврат[а]?|возврат\w* (?:запрещ\w*|невозмож\w*|не (?:предусмотр\w*|допуска\w*))|не возвращать|навсегда в резерве|бессрочн\w* в резерве)')
EARLY_PAYOUT = re.compile(r'(?:оплат\w*|перечисл\w*|выплат\w*|перевест\w*)[^.;!?]{0,58}?(?:без\s+' + EVIDENCE + r'|даже если [^.;!?]{0,30}не |независимо от\s+' + EVIDENCE + r')')
UPFRONT_PREPAY = re.compile(
    r'(?:(?:полн\w*|вс[юе]|100\s*%)\s+предоплат\w*|'
    r'(?:перевест\w*|переводить|перечислит\w*|оплат\w*|отправ\w*|скинуть|скидыва\w*)\s+(?:вс[юе]\s+)?'
    r'(?:предоплат\w*|сумм\w*|деньг\w*|[\d\s.,]+(?:руб(?:\.|\w*)|₽)?)\s*'
    r'(?:на\s+карт[уе]\b)?[.,!?]?\s*(?:сразу|впер[её]д|заранее|до\s+(?:отправк\w*|получен\w*|поставк\w*|при[её]мк\w*)))'
)
NEGATED_EARLY = re.compile(r'\bне\s+(?:выплачивать|переводить|перевести|перечислять|платить|оплачивать|отправлять|скинуть|скидывать)\b[^.,;!?]*')
MUST_PAY = re.compile(r'(?:обязател\w*\s+(?:оплат\w*|выплат\w*|перечисл\w*|перевес\w*)|(?:оплата|выплата|плат[её]ж) обязател\w*)')
MUST_NOT_PAY = re.compile(r'(?:не (?:платить|выплачивать|перечислять)|(?:оплата|выплата|плат[её]ж) запрещ\w*|запрещ\w* (?:платить|перечисл\w*|выплач\w*))')


def assess_risk_detail(message):
    raw = message.casefold().replace('ё', 'е')
    text = ' '.join(raw.split())
    # A prohibition under a different condition (for example after expiry) is consistent.
    same_outcome = re.search(r'той же|том же|тот же|те же', text)
    raw = re.sub(r'если акт подписан,?', 'при подписанном акте', raw)
    clauses = [' '.join(part.split()) for part in re.split(r'[.;,\n]|\bно\b', raw) if part.strip()]
    one_clause = any(MUST_PAY.search(part) and MUST_NOT_PAY.search(part) and
                     not re.search(r'просроч|если не |без приёмки|без приемки|до приемки|без подтверждения', part)
                     for part in clauses)
    if MUST_PAY.search(text) and MUST_NOT_PAY.search(text):
        # Match repeated conditions across sentences, preserving any qualifiers.
        required = {MUST_PAY.sub('', part).strip() for part in clauses if MUST_PAY.search(part)}
        forbidden = {MUST_NOT_PAY.sub('', part).strip() for part in clauses if MUST_NOT_PAY.search(part)}
        if same_outcome or one_clause or (required & forbidden) - {''}:
            return 'contradiction'
    if CYCLE.search(text):
        return 'circular'
    cleaned = NEGATED_EARLY.sub('', text)
    if IMPOSSIBLE_REFUND.search(text):
        return 'no_exit'
    if EARLY_PAYOUT.search(cleaned) or UPFRONT_PREPAY.search(cleaned):
        return 'unsafe_payout'
    return None


def assess_risk(message):
    detail = assess_risk_detail(message)
    return 'no_exit' if detail == 'unsafe_payout' else detail

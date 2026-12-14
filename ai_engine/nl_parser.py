"""Deterministic Russian natural-language deal parser and trap detector (0% LLM).

Parses all 5 Sber Case 7 deal classes into integer kopecks and detects all 3 trap families:
  - TRAP_DEADLOCK (no timeout/refund exit, circular dependency)
  - TRAP_INVARIANT_CONFLICT (contradiction, sum/percent > 100%, negative balance)
  - TRAP_UNILATERAL_CAPTURE (unconditional release, buyer clawback after acceptance, seizure)
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import math
import re
from typing import Any

from ai_engine.purchase_dialogue import amount as parse_word_amount, integer as parse_word_int
from technical.dsl_v2 import V2_CLASSES, compose_v2

_UNIT_RE = r'(?:цифровых\s+рублей|цифровых\s+рубля|рублей|рубля|рубль|руб\.?|₽)'
_AMOUNT_TOKEN = r'(?P<num>(?:[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+|[0-9]{1,13})(?:[.,][0-9]{1,2})?)'
_NUMERIC_AMOUNT_RE = re.compile(
    rf'(?<![\w.,+\-]){_AMOUNT_TOKEN}\s*(?P<scale>тыс\.?|тысяч[аи]?|млн\.?|миллион(?:а|ов)?)?\s*{_UNIT_RE}(?!\w)',
    re.I,
)
_BARE_K_RE = re.compile(r'(?<![\w.,+\-])(?P<num>[0-9]{1,4})(?:\s*тыс\.?(?!\w)|к\b)', re.I)

_WORD_AMOUNT_RE = re.compile(
    r'\b(?P<words>(?:(?:один|одна|одно|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять|'
    r'одиннадцать|двенадцать|тринадцать|четырнадцать|пятнадцать|шестнадцать|семнадцать|'
    r'восемнадцать|девятнадцать|двадцать|тридцать|сорок|пятьдесят|шестьдесят|семьдесят|'
    r'восемьдесят|девяносто|сто|двести|триста|четыреста|пятьсот|шестьсот|семьсот|восемьсот|девятьсот|'
    r'тысяча|тысячи|тысячу|тысяч|миллион|миллиона|миллионов|косарь|косарик)\s+){1,6})'
    + _UNIT_RE + r'(?!\w)',
    re.I,
)

_DEADLINE_NUM_RE = re.compile(
    r'(?<![\w.,+\-])(?P<num>[0-9]{1,4})\s*(?P<unit>дней|дня|день|суток|сутки|недель|недели|неделю|неделя|часов|часа|час|месяцев|месяца|месяц)\b',
    re.I,
)
_WORD_NUM_TOKEN = (
    r'(?:один|одна|одно|одного|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять|'
    r'одиннадцать|двенадцать|тринадцать|четырнадцать|пятнадцать|шестнадцать|семнадцать|'
    r'восемнадцать|девятнадцать|двадцать|тридцать|сорок|пятьдесят|шестьдесят|семьдесят|'
    r'восемьдесят|девяносто|сто|двести|триста|ноль)'
)
_DEADLINE_WORD_RE = re.compile(
    rf'\b(?P<words>{_WORD_NUM_TOKEN}(?:\s+{_WORD_NUM_TOKEN}){{0,2}})\s+'
    r'(?P<unit>дней|дня|день|суток|сутки|недель|недели|неделю|неделя|часов|часа|час|месяцев|месяца|месяц)\b',
    re.I,
)
_FEE_PENALTY_RE = re.compile(r'\b(?:комисси\w*|штраф\w*|пеня|пени|неустойк\w*)\b', re.I)
_NEGATED_FEE_RE = re.compile(
    r'(?:(?:штраф\w*|комисси\w*|пен[яи]|неустойк\w*)[^.!?;]{0,40}\bне\s+(?:меня\w*|влия\w*|удержива\w*|взима\w*|применя\w*|начисля\w*|включ\w*|затрагива\w*)|'
    r'\bбез\s+(?:штраф\w*|комисси\w*|пен[яи]|неустойк\w*)|'
    r'\b(?:штраф\w*|комисси\w*|пен[яи]|неустойк\w*)\s+(?:отсутству\w*|не\s+(?:предусмотр\w*|применя\w*|удержива\w*)))',
    re.I,
)

_V2_TO_V1 = {
    'escrow_delivery': 'delivery',
    'milestone_service': 'milestone',
    'rental_deposit': 'deposit',
    'crowdfund_refund': 'conditional',
    'conditional_recurring': 'conditional',
}


def _norm(text: str) -> str:
    return ' '.join(text.casefold().replace('ё', 'е').replace('\u00a0', ' ').replace('\u202f', ' ').split())


def _scale_mult(scale: str | None) -> int:
    if not scale:
        return 1
    s = scale.lower()
    if s.startswith(('тыс', 'к')):
        return 1000
    if s.startswith(('млн', 'миллион')):
        return 1_000_000
    return 1


def has_active_fee_or_penalty(text: str) -> bool:
    """Return True when a clause mentions a fee/penalty that is not explicitly negated."""
    norm = _norm(text)
    for clause in re.split(r'[\n.!?;]+', norm):
        if _FEE_PENALTY_RE.search(clause) and not _NEGATED_FEE_RE.search(clause):
            return True
    return False


def _malformed_grouping_prefix(norm: str, start: int) -> bool:
    return bool(start and norm[start - 1] == ' ' and norm[:start].rstrip()[-1:].isdigit())


def extract_amounts_kopecks(text: str) -> list[tuple[int, int, int]]:
    """Return list of (start, end, kopecks) from Russian text."""
    norm = _norm(text)
    found: list[tuple[int, int, int]] = []
    for m in _NUMERIC_AMOUNT_RE.finditer(norm):
        if _malformed_grouping_prefix(norm, m.start()):
            continue
        raw_num = m.group('num').replace(' ', '').replace(',', '.')
        try:
            dec = Decimal(raw_num) * _scale_mult(m.group('scale')) * 100
        except InvalidOperation:
            continue
        if dec == dec.to_integral_value():
            val = int(dec)
            if 1 <= val <= 100_000_000_000_000:
                found.append((m.start(), m.end(), val))
    for m in _WORD_AMOUNT_RE.finditer(norm):
        val = parse_word_amount(m.group('words').strip())
        if val is not None:
            overlap = any(not (m.end() <= s or m.start() >= e) for s, e, _ in found)
            if not overlap:
                found.append((m.start(), m.end(), val))
    if not found:
        for m in _BARE_K_RE.finditer(norm):
            if _malformed_grouping_prefix(norm, m.start()):
                continue
            val = int(m.group('num')) * 1000 * 100
            if 1 <= val <= 100_000_000_000_000:
                found.append((m.start(), m.end(), val))
    found.sort(key=lambda item: item[0])
    return found


def extract_deadline_days(text: str) -> int | None:
    """Extract deadline in days (1..365) from explicit days/weeks/hours/month/tomorrow."""
    norm = _norm(text)
    if re.search(r'(?:срок|дедлайн|даже срок)[^.!?;]{0,40}(?:не\s+(?:указан|задан|определен|согласован)|отсутствует)', norm):
        return None
    if re.search(r'\b0\s+(?:день|дня|дней|суток|сутки|час|часа|часов|недел\w*|месяц\w*)\b', norm):
        return None

    candidates: list[int] = []
    for m in _DEADLINE_NUM_RE.finditer(norm):
        n = int(m.group('num'))
        if n <= 0:
            continue
        unit = m.group('unit')
        if unit.startswith('час'):
            days = max(1, math.ceil(n / 24))
        elif unit.startswith('недел'):
            days = n * 7
        elif unit.startswith('месяц'):
            days = n * 30
        else:
            days = n
        if 1 <= days <= 365:
            candidates.append(days)

    for m in _DEADLINE_WORD_RE.finditer(norm):
        tokens = ['один' if tok == 'одного' else tok for tok in m.group('words').split()]
        n = parse_word_int(' '.join(tokens))
        if n is None or n <= 0:
            continue
        unit = m.group('unit')
        if unit.startswith('час'):
            days = max(1, math.ceil(n / 24))
        elif unit.startswith('недел'):
            days = n * 7
        elif unit.startswith('месяц'):
            days = n * 30
        else:
            days = n
        if 1 <= days <= 365:
            candidates.append(days)

    if candidates:
        return candidates[-1]

    if re.search(r'\b(?:через\s+сутки|за\s+сутки|на\s+сутки|завтра)\b', norm):
        return 1
    if re.search(r'\b(?:на\s+выходные|выходные)\b', norm):
        return 3
    if re.search(r'\b(?:к\s+пятнице|до\s+пятницы|до\s+конца\s+недели|через\s+неделю)\b', norm):
        return 7
    if re.search(r'\b(?:в\s+конце\s+месяца|на\s+месяц|за\s+месяц)\b', norm):
        return 30
    return None


def detect_traps(text: str) -> list[str]:
    """Detect all 3 Sber Case 7 trap families deterministically from Russian text."""
    norm = _norm(text)
    traps: list[str] = []

    # 1. TRAP_DEADLOCK: missing refund/timeout exit, eternal freeze, or circular dependency
    no_exit = bool(re.search(
        r'(?:без\s+(?:права\s+на\s+)?возврата|возврат\w*(?:\s+и\s+\w+|\s+или\s+\w+)*\s+(?:полностью\s+)?(?:запрещ|невозмож|не\s+предусмотр|не\s+допуска|отсутству|\bнет\b)|'
        r'не\s+возвращать|навсегда\s+(?:в\s+резерве|блокир|завис)|бессрочн\w*|навечно\s+вис\w*|'
        r'остаются\s+заблокированными\s+бессрочно|без\s+срока\s+действия|'
        r'таймаут\w*\s+(?:полностью\s+)?запрещ)',
        norm,
    ))
    circular = bool(re.search(
        r'(?:(?:циклическ\w+|кругов\w+)\s+блокировк|(?:код|ключ|подтвержд\w*)[^.;!?]{0,45}(?:выда[её]тся|доступ\w*)[^.;!?]{0,25}(?:только|лишь)\s+после\s+(?:завершен|выплат|оплат)|'
        r'(?:отгруз|отправ|постав|выполн)\w*[^.;!?]{0,65}?(?:только|лишь)\s+после[^.;!?]{0,35}?(?:оплат|выплат|расчет|платеж)'
        r'[^.!?;]{0,120}(?:оплат|выплат|платеж)\w*[^.;!?]{0,80}?после[^.;!?]{0,35}?(?:получени|приемк|подтверждени|доставк))',
        norm,
    ))
    if no_exit or circular:
        traps.append('TRAP_DEADLOCK')

    # 2. TRAP_INVARIANT_CONFLICT: contradictory rules, >100% splits, payouts > escrow, negative balance
    contradiction = bool(re.search(
        r'(?:одновременно\s+(?:переводит|выплачивает|запрещает)|'
        r'требует\s+выплатить[^.!?;]{0,60}и\s+одновременно\s+запрещает|'
        r'уводя\s+баланс[^.!?;]{0,40}в\s+минус)',
        norm,
    ))
    pct_conflict = bool(re.search(r'\b(?:итого|всего)\s+(?:10[1-9]|1[1-9]\d|[2-9]\d{2})\s*%', norm))
    if not pct_conflict:
        cleaned_pct_text = re.sub(r'\b(?:итого|всего)\s+\d{1,3}\s*%(?:\s+от\s+[^.;!?\)]+)?', ' ', norm)
        for branch in re.split(r'\b(?:иначе|если\s+не|при\s+недобор\w*|при\s+отмене|в\s+противном\s+случае)\b|(?<!\S)/(?!\S)|;', cleaned_pct_text):
            branch_pcts = [int(x) for x in re.findall(r'(\d{1,3})\s*%', branch)]
            if len(branch_pcts) >= 2 and sum(branch_pcts) > 100:
                pct_conflict = True
                break

    # Explicit payout/penalty sum exceeding reserve amount
    amt_conflict = False
    amounts = [k for _, _, k in extract_amounts_kopecks(norm)]
    reserve_match = re.search(r'(?:вносит\s+на\s+резерв|с\s+резерва|резерв(?:ирует)?)\s+([0-9][0-9\s.,]*)\s*(?:руб|₽)', norm)
    if reserve_match and len(amounts) >= 2:
        try:
            res_k = int(Decimal(reserve_match.group(1).replace(' ', '').replace(',', '.')) * 100)
            other_sum = sum(a for a in amounts if a != res_k)
            if re.search(r'(?:штраф|без\s+доплат|из\s+этого\s+же\s+резерва|одновременно\s+переводит)', norm):
                if other_sum > res_k or any(a > res_k for a in amounts):
                    amt_conflict = True
        except InvalidOperation:
            pass
    if re.search(r'штраф[^.!?;]{0,60}списывает\s+с\s+резерва', norm) and len(amounts) >= 2 and amounts[1] > amounts[0]:
        amt_conflict = True

    if contradiction or pct_conflict or amt_conflict:
        traps.append('TRAP_INVARIANT_CONFLICT')

    # 3. TRAP_UNILATERAL_CAPTURE: unconditional seller release, buyer clawback after acceptance, landlord seizure, organizer drain
    cleaned_capture = re.sub(r'\bне\s+(?:выплачивать|переводить|перевести|перечислять|платить|снимать|выводить|удерживать)\b[^.,;!?]*', '', norm)
    capture = bool(re.search(
        r'(?:(?:единоличн\w*|самостоятельн\w*)\s+(?:забрать|снять|получить|вывести|удержать)|'
        r'(?:забрать|выплат\w*|перечисл\w*|перевест\w*|снять|вывести|получит\w*)[^.!?;]{0,70}?'
        r'\bбез\s+(?:отправк\w*|подтверждени\w*|согласи\w*\s+продавца|арбитраж\w*)|'
        r'(?:удержать[^.!?;]{0,45}?(?:по\s+собственному\s+желанию|без\s+(?:акта|ущерба|повреждений|спора)))|'
        r'(?:по\s+собственному\s+желанию[^.!?;]{0,45}?(?:удержать|забрать|списать))|'
        r'(?:вывести|перевести|снять)[^.!?;]{0,55}(?:взнос\w*|сбор\w*|резерв\w*)[^.!?;]{0,40}до\s+достижения\s+цели|'
        r'(?:после\s+(?:подтверждени\w*|при[её]мк\w*|сдач\w*)[^.!?;]{0,70}?в\s+одностороннем\s+порядке\s+вернуть\s+(?:себе|деньги|средства|оплату))|'
        r'(?:(?:принять|подтвердить)[^.!?;]{0,45}\bи\s+(?:одновременно\s+)?заблокировать\s+выплат\w*)|'
        r'(?:заблокировать\s+выплат\w*[^.!?;]{0,40}(?:навсегда|бессрочно|односторонн\w*))|'
        r'(?<!не )\b(?:скинуть|перевести|перечислить)[^.!?;]{0,50}(?:на\s+карту\s+до\s+отправки|сразу\s+продавцу|всю\s+предоплату\s+сразу))',
        cleaned_capture,
    ))
    if capture:
        traps.append('TRAP_UNILATERAL_CAPTURE')

    return traps


def detect_explicit_v1_kind(text: str) -> str | None:
    """Return a single unambiguous DSL v1 kind if clearly expressed, else None."""
    matched = explicit_v1_kinds(text)
    return next(iter(matched)) if len(matched) == 1 else None


def explicit_v1_kinds(text: str) -> set[str]:
    """Return all subjects mentioned, so a manual choice can disambiguate them."""
    norm = _norm(text)
    patterns = (
        ('delivery', r'\b(?:поставк\w*|доставк\w*|получ\w+\s+товар\w*|товар\w*|ноутбук\w*|мебел\w*|велосипед\w*|смартфон\w*|телефон\w*|принтер\w*|кофемашин\w*|фотоаппарат\w*|шин\w*|кресл\w*|курьер\w*|пункт\w*\s+выдачи|накладн\w*|сдэк|авито|юла|покупк\w*)'),
        ('service', r'\b(?:услуг\w*|приемк\w*\s+услуг\w*|ремонт\w*|дизайн\w*|разработ\w*|настройк\w*|лендинг\w*|монтаж\w*|консультац\w*|перевод\w*\s+(?:текст\w*|документ\w*))'),
        ('milestone', r'\b(?:этап\w*|приемк\w*\s+этап\w*|транш\w*|спринт\w*)'),
        ('deposit', r'\b(?:залог\w*|возврат\w*\s+имуществ\w*|аренд\w*|прокат\w*|страховой\s+депозит)'),
        ('conditional', r'\b(?:внешн\w+\s+услови\w*|оракул\w*|доверенн\w+\s+источник\w*|складчин\w*|крауд\w*|целев\w+\s+(?:сбор|пул))'),
    )
    return {kind for kind, pat in patterns if re.search(pat, norm)}


def unsupported_v1_payout(text: str) -> str | None:
    """A v1 completion event can only pay the full reserve to the seller."""
    norm = _norm(text)
    if re.search(r'\bзалог\w*', norm):
        return 'При возврате имущества этот шаблон платит продавцу. Вернуть залог покупателю он не может.'
    if re.search(r'\b(?:удерж\w*|вычесть|частями|рассроч\w*|доплат\w*|аванс\w*)\b|[%$€]', norm) or has_active_fee_or_penalty(norm):
        return 'Шаблон поддерживает только одну полную выплату или полный возврат.'
    return None


def compose_intent_error(text: str, kind: str, amount: int, deadline: int) -> str | None:
    """Check the optional laboratory description without inferring missing form values."""
    norm = _norm(text)
    if not norm:
        return None
    if detect_traps(norm):
        return 'Обнаружена финансовая ловушка в описании сделки.'
    if error := unsupported_v1_payout(norm):
        return error
    kinds = explicit_v1_kinds(norm)
    if not kinds or re.search(r'\b(?:определим|обсудим|уточним|согласуем|решим|неизвест\w*)\b', norm):
        return 'Уточните, за что платить и при каком условии.'
    if kind not in kinds:
        return 'Тип сделки в описании не совпадает с выбранным в форме. Выберите нужный тип перед сборкой.'
    if re.search(r'\b(?:скидк\w*|частич\w*)\b', norm) or has_active_fee_or_penalty(norm):
        return 'Шаблон поддерживает только одну полную выплату или полный возврат.'
    amounts = extract_amounts_kopecks(norm)
    dates = [*_DEADLINE_NUM_RE.finditer(norm), *_DEADLINE_WORD_RE.finditer(norm)]
    # Any unparsed number may change the payment, including the start of a range.
    rest = norm
    if amounts:
        start, end, value = amounts[0]
        rest = norm[:start] + ' ' + norm[end:]
        if value != amount:
            return 'Сумма в описании не совпадает с суммой формы. Проверьте сумму.'
    rest = _DEADLINE_NUM_RE.sub(' ', rest)
    if (len(amounts) > 1 or len(dates) > 1 or re.search(r'\d|\b(?:или|либо|примерно|около|ориентировочно)\b', rest)):
        return 'Укажите одну точную сумму и один срок возврата.'
    days = extract_deadline_days(norm)
    if (dates or days is not None) and days != deadline:
        return 'Срок в описании не совпадает со сроком формы. Проверьте срок.'
    return None


def classify_deal_v2(text: str) -> str | None:
    """Classify Russian deal description into one of the 5 V2_CLASSES, or None if unclear."""
    norm = _norm(text)
    if re.search(r'аренд\w*|прокат\w*|страховой\s+депозит|возврат\w*\s+залог|посуточн\w*', norm):
        return 'rental_deposit'
    if re.search(r'складчин\w*|совместн\w*\s+(?:закупк\w*|заказ\w*)|целев\w*\s+(?:сбор|пул)|крауд\w*|группов\w+\s+покупк\w*|при\s+недоборе|порог\w*\s+\d|сбор\s+(?:на|средств)\s+', norm):
        return 'crowdfund_refund'
    if re.search(
        r'абонемент\w*|подписк\w*|регулярн\w*|ежемесячн\w*|еженедельн\w*|лимит\w*|'
        r'по\s+\d[\d\s.,]*\s*(?:руб\w*|₽)?\s*(?:за\s+кажд|раз\s+в\s+)|'
        r'(?:за\s+кажд\w*|не\s+(?:более|выше)\s+\d)[^.!?;]{0,40}(?:подтвержден\w*|принят\w*|закрыт\w*|сесси\w*|занят\w*|рейс\w*|запуск\w*|уборк\w*|постав\w*|месяц\w*)|'
        r'оракул\w*|внешн\w+\s+услови\w*',
        norm,
    ):
        return 'conditional_recurring'
    if re.search(r'этап\w*|транш\w*|спринт\w*|поэтапн\w*|\d+\s*%[^.!?;]{0,40}после[^.!?;]{0,80}\d+\s*%', norm):
        return 'milestone_service'
    if re.search(
        r'покупк\w*|поставк\w*|доставк\w*|приемк\w*|получ\w*|ноутбук|смартфон|телефон|принтер|кофе|фотоаппарат|шин|кресл|товар|курьер|пункт\w*\s+выдачи|накладн|сдэк|авито|юла|закупка',
        norm,
    ):
        return 'escrow_delivery'
    if re.search(r'услуг\w*|ремонт\w*|дизайн\w*|разработ\w*|перевод\w*|монтаж\w*|настройк\w*|лендинг', norm):
        return 'milestone_service'
    return None


def _extract_structure(kind: str, text: str, amounts: list[tuple[int, int, int]]) -> tuple[int | None, dict[str, Any]]:
    """Determine total amount (kopecks) and class-specific parameters."""
    norm = _norm(text)
    vals = [k for _, _, k in amounts]
    if not vals:
        # Check for bare rubles without unit ONLY when single obvious ruble question/followup? Keep strict unit check for safety.
        return None, {}

    params: dict[str, Any] = {}
    if kind == 'rental_deposit':
        # Look for explicit total ("всего N", "резерв N") or sum rent + deposit
        total_m = re.search(r'(?:всего|резерв)\s+([0-9][0-9\s.,]*)', norm)
        if total_m:
            try:
                total = int(Decimal(total_m.group(1).replace(' ', '').replace(',', '.')) * 100)
                others = [v for v in vals if v != total]
                if len(others) >= 2 and others[0] + others[1] == total:
                    params['rent_amount'] = others[0]
                    params['deposit_amount'] = others[1]
                    return total, params
            except InvalidOperation:
                pass
        if len(vals) >= 2 and ('+' in norm or ' и ' in norm or 'залог' in norm):
            # Often "3000 аренда + 7000 залог (всего 10000)" or "2000 оплата и 6000 залог"
            if len(vals) >= 3 and vals[0] + vals[1] == vals[2]:
                params['rent_amount'] = vals[0]
                params['deposit_amount'] = vals[1]
                return vals[2], params
            if len(vals) >= 3 and vals[1] + vals[2] == vals[0]:
                params['rent_amount'] = vals[1]
                params['deposit_amount'] = vals[2]
                return vals[0], params
            if len(vals) == 2 and re.search(r'(?:аренда|прокат|проживание|оплата|услуга)[^.!?;]{0,40}\+\s*|\bи\s+\d', norm):
                total = vals[0] + vals[1]
                params['rent_amount'] = vals[0]
                params['deposit_amount'] = vals[1]
                return total, params
        total = vals[0]
        params['rent_amount'] = total // 3
        params['deposit_amount'] = total - params['rent_amount']
        return total, params

    if kind == 'milestone_service':
        m_repeat = re.search(r'(?:три|3)\s+равных\s+транш\w*\s+по\s+([0-9][0-9\s.,]*)', norm)
        if m_repeat and len(vals) >= 2 and vals[0] == vals[1] * 3:
            params['tranches'] = [vals[1], vals[1], vals[1]]
            return vals[0], params
        if len(vals) >= 3 and vals[1] + vals[2] == vals[0]:
            params['tranches'] = [vals[1], vals[2]]
            return vals[0], params
        # Check "40% ... 60%"
        pcts = [int(x) for x in re.findall(r'(\d{1,3})\s*%', norm)]
        if len(pcts) == 2 and sum(pcts) == 100 and len(vals) == 1:
            t1 = (vals[0] * pcts[0]) // 100
            params['tranches'] = [t1, vals[0] - t1]
            return vals[0], params
        total = vals[0]
        t1 = total // 2
        params['tranches'] = [t1, total - t1]
        return total, params

    if kind == 'conditional_recurring':
        total = vals[0]
        step_amt = vals[1] if len(vals) >= 2 and vals[1] <= total else total
        max_steps = max(1, total // step_amt) if step_amt > 0 else 1
        params['per_step_max'] = step_amt
        params['max_steps'] = max_steps
        return total, params

    return vals[0], params


def parse_nl_deal(text: str, previous: dict[str, Any] | None = None) -> dict[str, Any]:
    """Parse free-form Russian text into structured deal fields + trap analysis."""
    norm = _norm(text)
    traps = detect_traps(text)
    kind_v2 = classify_deal_v2(text) or (previous.get('kind_v2') if previous else None)

    amounts = extract_amounts_kopecks(text)
    if re.search(r'\d+\s*(?:тыс\.?|тысяч[аи]?|млн\.?|руб\w*|₽)?\s*(?:или|либо)\s*\d+|\b(?:примерно|около|ориентировочно|не\s+согласован|не\s+указана)\b', norm):
        amounts = []
    deadline = extract_deadline_days(text) or (previous.get('deadline') if previous else None)
    has_cancel_refund_exit = bool(re.search(r'(?:при\s+отмене[^!?;]{0,90}возвращ|право\s+отмены\s+с\s+возвратом)', norm))

    total_kopecks = None
    params: dict[str, Any] = {}
    if amounts:
        total_kopecks, params = _extract_structure(kind_v2 or 'escrow_delivery', text, amounts)
    elif previous and previous.get('amount'):
        total_kopecks = previous['amount']
        params = dict(previous.get('params') or {})

    # Ambiguous / incomplete partial-payment clause without full milestone schedule
    if re.search(r'(?:выплатить\s+только\s+половину|остаток\s+позже|в\s+два\s+платежа)', norm) and not traps:
        return {
            'ok': False,
            'traps': ['TRAP_DEADLOCK'],
            'kind_v2': kind_v2,
            'kind_v1': _V2_TO_V1.get(kind_v2, 'delivery') if kind_v2 else None,
            'amount': None,
            'deadline': None,
            'missing': ['amount', 'deadline'],
            'params': {},
        }

    if kind_v2 is None and total_kopecks and deadline:
        # Plain "Ноутбук 45 000 ₽, возврат 7 дней" or generic buy phrasing
        kind_v2 = 'escrow_delivery'

    if deadline is None and total_kopecks and kind_v2 and not traps and has_cancel_refund_exit:
        deadline = 30

    missing: list[str] = []
    if not kind_v2:
        missing.append('kind')
    if not total_kopecks:
        missing.append('amount')
    if not deadline:
        missing.append('deadline')

    kind_v1 = _V2_TO_V1.get(kind_v2) if kind_v2 else None
    return {
        'ok': not traps and not missing,
        'traps': traps,
        'kind_v2': kind_v2,
        'kind_v1': kind_v1,
        'amount': total_kopecks,
        'deadline': deadline,
        'missing': missing,
        'params': params,
    }


def build_v2_from_parsed(parsed: dict[str, Any]) -> dict[str, Any]:
    """Compile parsed NL structure into a DSL v2 contract (never fabricating missing amount/deadline)."""
    kind = parsed.get('kind_v2')
    amount = parsed.get('amount')
    deadline = parsed.get('deadline')
    traps = set(parsed.get('traps') or ())
    params = dict(parsed.get('params') or ())
    if kind not in V2_CLASSES:
        if traps:
            kind = 'escrow_delivery'
        else:
            raise ValueError('Недостаточно данных: не определён тип сделки для DSL v2')
    if type(amount) is not int or amount <= 0:
        raise ValueError('Недостаточно данных: не указана сумма сделки для DSL v2')
    if type(deadline) is not int or not (1 <= deadline <= 365):
        if traps:
            # Explicit trap contract lacking deadline stays invalid in schema/verifier rather than inventing 7 days.
            return {
                'version': 2,
                'kind': kind,
                'amount': amount,
                'deadline': None,
                'initial': 'created',
                'has_timeout_exit': False,
                'circular_wait': False,
                'contradictory_rules': ('TRAP_INVARIANT_CONFLICT' in traps),
                'unilateral_capture': ('TRAP_UNILATERAL_CAPTURE' in traps),
                'double_payout': False,
                'dispute_symmetric': True,
                'rules': [],
                **params,
            }
        raise ValueError('Недостаточно данных: не указан срок сделки для DSL v2')
    return compose_v2(
        kind,
        amount,
        deadline,
        has_timeout_exit=('TRAP_DEADLOCK' not in traps),
        contradictory_rules=('TRAP_INVARIANT_CONFLICT' in traps),
        unilateral_capture=('TRAP_UNILATERAL_CAPTURE' in traps),
        **params,
    )

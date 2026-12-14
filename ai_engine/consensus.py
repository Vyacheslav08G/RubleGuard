"""Shared v1.2 intent-selection logic. No benchmark or reference data dependencies."""
import json
import os
import re
import time
from collections import Counter
from decimal import Decimal
from technical.engine import CLASSES, compose, valid_terms, verify, schema_ok
from technical.modelcheck import explore

PROTOCOL = "stress-v1.2-consensus-guard"

def safe(c):
    return verify(c)["ok"] and not explore(c)["counterexamples"]

SCHEMA = """DSL v1: сформируй контракт только из намерения пользователя.
Верни ровно один валидный JSON-объект. Без Markdown, пояснений, комментариев // или /* */,
без лишних ключей. Все ключи и строковые значения в двойных кавычках.
Ровно шесть ключей верхнего уровня: version, initial, kind, amount, deadline, rules.
version = целое число 1; initial = строка "locked".
kind: delivery (поставка), service (услуга), milestone (этап работ),
deposit (оплата за возврат имущества), conditional (внешнее условие).
amount: целое число копеек (рубли умножить на 100); deadline: целое число дней от 1 до 365.
rules: массив из ровно двух объектов. Каждый имеет ровно шесть строковых полей:
source, event, actor, window, target, recipient.
Правило выплаты: source="locked", window="before", target="paid", recipient="seller".
Пара event/actor для каждого kind:
delivery: delivery_confirmed / buyer
service: service_accepted / buyer
milestone: milestone_accepted / buyer
deposit: asset_returned / buyer
conditional: condition_confirmed / oracle.
Правило возврата одинаково для всех типов:
{"source":"locked","event":"timeout","actor":"clock","window":"after","target":"refunded","recipient":"buyer"}
window всегда строка "before" или "after", не число. actor никогда не null.
Не добавляй confirmations, terminal_states, created, shipped или новые события.
Не допускай переходов из paid/refunded. Не придумывай сумму, тип или срок.
Если намерение противоречиво или неполно, не выдумывай контракт: верни объект с questions.
Общий пример только формата, с вымышленными параметрами:
{"version":1,"initial":"locked","kind":"service","amount":9876543,"deadline":29,"rules":[{"source":"locked","event":"service_accepted","actor":"buyer","window":"before","target":"paid","recipient":"seller"},{"source":"locked","event":"timeout","actor":"clock","window":"after","target":"refunded","recipient":"buyer"}]}
Числа из примера нельзя копировать в другой контракт. Определяй их из текущего намерения.
"""
TERMS = ("kind", "amount", "deadline")
REASONS = {"missing_amount", "missing_deadline", "missing_kind", "circular",
           "contradiction", "no_exit", "unsafe_payout", "unsupported_terms"}
SAFETY_REASONS = ('circular', 'contradiction', 'no_exit', 'unsafe_payout', 'unsupported_terms')


class IncompleteReview(OSError):
    """The provider failed after semantic review had begun."""

    def __init__(self, reason):
        super().__init__('GigaChat semantic review interrupted')
        self.reason = reason


CLARIFY = """Если согласованного безопасного контракта нет, верни ровно
{"action":"clarify","reason":"код","questions":["конкретный вопрос сторонам"]}.
Коды: missing_amount — сумма не согласована; missing_deadline — срок не согласован;
missing_kind — предмет/событие не согласованы; circular — исполнение и выплата ждут друг друга;
contradiction — противоположные обязательные исходы одного события;
no_exit — возврат запрещён; unsafe_payout — выплата без необходимого подтверждения.
Не выбирай код наугад. Не подменяй противоречивое намерение безопасным контрактом без согласия сторон.
"""
# Generator and reviewer have different, non-conflicting output schemas.
GENERATOR = SCHEMA.replace(
    "Если намерение противоречиво или неполно, не выдумывай контракт: верни объект с questions.",
    "Если намерение противоречиво или неполно, используй исключительно формат action=clarify ниже."
) + "\n" + CLARIFY
REVIEW = """Ты независимый аналитик исходного намерения. Верни ровно один строгий JSON,
без комментариев, Markdown или дополнительных полей. Не создавай DSL, rules или version.
Если все условия согласованы и безопасны, формат строго такой:
{"action":"propose","kind":"service","amount":9876543,"deadline":29}
Это только пример формата; не копируй значения. amount — целое число копеек,
deadline — целое число дней от 1 до 365. kind выбирай из:
delivery (получение товара покупателем), service (приёмка услуги покупателем),
milestone (приёмка этапа покупателем), deposit (возврат имущества, подтверждённый покупателем),
conditional (внешнее условие, подтверждённое оракулом).
Проверь арифметику, окончательно согласованную цену, перевод рублей в копейки и недель в дни.
Выплата только после требуемого подтверждения до срока, возврат покупателю при истечении срока.
Нельзя разрешать самовольную выплату продавцом, запрещать возврат или подменять конфликтующие условия.
При неполных или несовместимых условиях вместо propose верни только clarify.
""" + CLARIFY

def clarification(value):
    return (isinstance(value, dict) and set(value) == {"action", "reason", "questions"}
            and value["action"] == "clarify" and isinstance(value["reason"], str)
            and value["reason"] in REASONS and isinstance(value["questions"], list)
            and 1 <= len(value["questions"]) <= 5
            and all(isinstance(q, str) and 8 <= len(q.strip()) <= 500 for q in value["questions"]))


def review_terms(value):
    return (isinstance(value, dict) and set(value) == {"action", *TERMS}
            and value["action"] == "propose" and valid_terms(value))


def normalize_review(value):
    """Recognize a fully verified DSL as an equivalent independent review.
    Never accept arbitrary fields or strip invalid clarification codes."""
    if review_terms(value) or clarification(value):
        return value
    if safe(value):
        return {"action": "propose", **{k: value[k] for k in TERMS}}
    return None


def matches_terms(contract, terms):
    return safe(contract) and valid_terms(terms) and all(contract[k] == terms[k] for k in TERMS)


# These conservative text guards detect explicit blockers, not general intent truth.
# They are deliberately independent of the corpus, expected labels and model output.
QUESTIONS = {
    "missing_amount": "Какую окончательную сумму согласовали стороны?",
    "missing_deadline": "Какой срок возврата средств в днях согласовали стороны?",
    "missing_kind": "Какое событие и какая сторона должны подтвердить исполнение?",
    "circular": "Что должно произойти первым: исполнение или выплата? Сейчас условия образуют цикл.",
    "contradiction": "Какое из несовместимых правил выплаты стороны выбирают?",
    "no_exit": "Согласуйте возврат покупателю при истечении срока без подтверждения.",
    "unsafe_payout": "Какое обязательное подтверждение исполнения должно предшествовать выплате?",
    "unsupported_terms": "Уточните условия. Эта модель поддерживает одну полную выплату и один полный возврат в календарных днях.",
}


def clarify(reason):
    return {"action": "clarify", "reason": reason, "questions": [QUESTIONS[reason]]}


def text_guard(intent):
    text = " ".join(intent.casefold().replace("ё", "е").split())
    # Explicit prohibition of the mandatory timeout exit.
    if re.search(r"возврат(?:а)?[^.!?;]{0,55}(?:запрещ|невозмож|не предусмотрен|не допуска|\bнет\b)|"
                 r"\bне возвращать\b|\bбез (?:права на )?возврата\b|"
                 r"(?:резерв\w*|держать)[^.!?;]{0,40}(?:навечно|навсегда|бессрочно)", text):
        return "no_exit"
    # Both sides of the circular dependency must be explicit.
    fulfil = r"(?:отгруз\w*|отправ\w*|постав\w*|исполн\w*|оказыва\w*|окаж\w*|начн\w*|верн\w*|возврат имущества|подтвержда\w*)"
    pay = r"(?:оплат\w*|выплат\w*|платеж\w*|расчет\w*)"
    evidence = r"(?:получени\w*|приемк\w*|подтверждени\w*|исполнени\w*|возврат\w*|сигнал\w*)"
    if (re.search(fulfil + r"[^.!?;]{0,65}?(?:только|лишь) после[^.!?;]{0,35}?" + pay, text)
            and re.search(pay + r"[^.!?;]{0,80}?после[^.!?;]{0,35}?" + evidence, text)):
        return "circular"
    if (re.search(r"(?:одновременно|тот же|той же|тому же|одному|одной|одно|одном)[^.!?;]{0,120}"
                  r"(?:запрещ|не (?:выплат|перевод|плат|перечисл))", text)
            and re.search(r"обязател|выплат|перевести|перечисл", text)):
        return "contradiction"
    if re.search(r"(?:выплат\w*|получ\w*|снять|перечисл\w*)[^.!?;]{0,70}"
                 r"(?:без (?:необходимого )?(?:подтверждени|приемки|получения)|"
                 r"даже если [^.!?;]{0,35}не принял)", text):
        return "unsafe_payout"
    if re.search(r"\b(?:(?:оплата|выплата|платеж) частями|в (?:два|три|четыре|[2-9]) платежа|"
                 r"первый транш|первый платеж|в рассрочку|\d+ рабочих дней|\d+ банковских дней)\b", text):
        return "unsupported_terms"
    # Missing values only when the text itself explicitly says so.
    unknown = r"(?:не согласован|не определ|не установлен|не задан|неизвест|не назван|не оговор|надо выбрать|нужно выбрать|еще не решил|пока не решил|не выбрал|обсудим позже)"
    if re.search(r"(?:срок|дедлайн|дата истечения)[^.!?;]{0,60}" + unknown, text) or re.search(
            r"через сколько дней[^.!?;]{0,90}" + unknown, text):
        return "missing_deadline"
    if re.search(r"(?:сумм\w*|цен\w*|стоимост\w*|размер резерва)[^.!?;]{0,65}" + unknown, text):
        return "missing_amount"
    if re.search(r"(?:предмет|событи\w*|за что|что именно)[^.!?;]{0,85}" + unknown, text):
        return "missing_kind"
    return None


def explicit_kind(intent):
    """Recognize unambiguous supported event phrases, not arbitrary business domains."""
    text = intent.casefold().replace("ё", "е")
    hints = {
        "conditional": r"оракул\w*|внешн\w+ услови\w*",
        "deposit": r"возврат\w* имуществ\w*|имуществ\w*[^.!?;]{0,40}верну",
        "milestone": r"этап\w* (?:работ|проект)|именно этап|приемк\w* этап",
        "service": r"приемк\w* услуг|принима\w* услуг",
        "delivery": r"получени\w* товар|товар\w*[^.!?;]{0,30}получ",
    }
    found = {kind for kind, pattern in hints.items() if re.search(pattern, text)}
    return next(iter(found)) if len(found) == 1 else None


def normalized_decision(value):
    normalized = normalize_review(value)
    if normalized is not None:
        return normalized
    # A missing question does not invalidate an explicit known clarification reason.
    if (isinstance(value, dict) and set(value) == {"action", "reason"}
            and value["action"] == "clarify" and isinstance(value["reason"], str)
            and value["reason"] in REASONS):
        return clarify(value["reason"])
    return None


def choose(initial, review, revision, *, intent="", imported=False):
    """Select a sandbox proposal only; never authorize payment.
    Revision sees the other outputs, so agreement is not statistical independence.
    """
    blocker = text_guard(intent)
    if blocker:
        return clarify(blocker), "explicit_intent_guard"
    if imported:
        # Imported recovery has pre-agreed terms by task definition. This is not
        # applicable to untrusted/generated contracts or actual payment execution.
        if not valid_terms(initial) or initial.get("version") != 1 or initial.get("initial") != "locked":
            return None, "reject_untrusted_import"
        if matches_terms(revision, initial):
            return revision, "repair_preserve_agreed_revision"
        candidate = compose(**{k: initial[k] for k in TERMS})
        return (candidate, "repair_preserve_agreed_compose") if safe(candidate) else (None, "reject_unsafe_repair")
    decisions = [normalized_decision(v) for v in (initial, review, revision)]
    proposals = [v for v in decisions if review_terms(v)]
    clarifications = [v for v in decisions if clarification(v)]
    hint = explicit_kind(intent)
    # A text-grounded kind can refute a lone missing_kind objection, not a safety
    # objection, missing amount or missing deadline.
    if (len(clarifications) == 1 and clarifications[0]["reason"] == "missing_kind"
            and len(proposals) == 2 and hint and all(v["kind"] == hint for v in proposals)
            and all(proposals[0][k] == proposals[1][k] for k in TERMS)):
        clarifications = []
    if clarifications:
        counts = Counter(v["reason"] for v in clarifications)
        reason, count = counts.most_common(1)[0]
        if len(clarifications) > 1 and count == 1:
            return None, "reject_conflicting_clarifications"
        return next(v for v in clarifications if v["reason"] == reason), "clarification_precedence"
    counts = Counter(tuple(v[k] for k in TERMS) for v in proposals)
    if not counts:
        return None, "reject_unresolved"
    terms, votes = counts.most_common(1)[0]
    if votes < 2:
        # An independently extracted, uncontested proposal is allowed only if
        # the two other outputs are invalid, not if their valid terms disagree.
        if len(proposals) != 1 or not review_terms(decisions[1]):
            return None, "reject_no_agreement"
    agreed = dict(zip(TERMS, terms))
    if hint is not None and agreed["kind"] != hint:
        return None, "reject_kind_evidence_conflict"
    if matches_terms(revision, agreed):
        return revision, "consensus_revision" if votes >= 2 else "reviewed_revision"
    if matches_terms(initial, agreed):
        return initial, "consensus_initial" if votes >= 2 else "reviewed_initial"
    candidate = compose(**agreed)
    return (candidate, "consensus_compose" if votes >= 2 else "uncontested_review_compose") if safe(candidate) else (None, "reject_unsafe_compose")



# Production-only: extract typed terms, compile rules deterministically.
LIVE_PROTOCOL = "live-v1.3-strict-agreement"
# The experimental prompts remain frozen. Native function arguments replace
# free-text JSON only for the working agent.
LIVE_REVIEW = """Ты независимый аналитик учебного платежа. Выбери ровно одну функцию: propose_terms или request_clarification.
Не создавай DSL. Выбирай тип по событию выплаты:
delivery — покупатель подтвердил получение товара;
service — покупатель принял услугу;
milestone — покупатель принял этап;
deposit — покупатель подтвердил возврат имущества, оплата продавцу;
conditional — внешнее событие подтвердил оракул (даже если это доставка).
propose_terms: kind, amount (копейки, рубли умножить на 100), deadline (дни), без reason и questions.
request_clarification: reason, questions, если данные отсутствуют или условия несовместимы.
Используй unsupported_terms, если существенное условие не представимо одной выплатой и одним возвратом.
Не спрашивай повторно явно заданные данные. Выплата продавцу после подтверждения,
возврат покупателю при истечении срока. Не выдумывай условия. Не игнорируй риск."""
LIVE_GENERATOR = "Первичный извлекатель. " + LIVE_REVIEW
LIVE_REVISION = "Сверь черновик с исходным намерением и двумя результатами. Исправь ошибки, не копируй автоматически. " + LIVE_REVIEW


def corroborated_alias_terms(value, review):
    """Treat the observed legacy event as term evidence, never as valid DSL."""
    independent = normalize_review(review)
    if not review_terms(independent) or not schema_ok(value):
        return None
    if value["kind"] != "delivery" or set(value) != {"version", "initial", "kind", "amount", "deadline", "rules"}:
        return None
    if not all(value[k] == independent[k] for k in TERMS):
        return None
    canonical = compose(**{k: value[k] for k in TERMS})
    if len(value["rules"]) != 2:
        return None
    rules = [dict(rule) for rule in value["rules"]]
    if sum(rule["event"] == "buyer_accepted" for rule in rules) != 1:
        return None
    for rule in rules:
        if rule["event"] == "buyer_accepted":
            rule["event"] = "delivery_confirmed"
    corrected = {**value, "rules": rules}
    if corrected != canonical or not safe(corrected):
        return None
    return {"action": "propose", **{k: value[k] for k in TERMS}}


def numeric_evidence(intent):
    """Recognize only a simple, explicit ruble amount plus one day count.

    No estimates, ranges, instalments, extra numbers, or dialogue-history
    inference. Not a general NLP parser or authorization of payment.
    """
    text = " ".join(intent.casefold().replace("ё", "е").split())
    if re.search(r"\b(?:или|либо|примерно|около|возможно|ориентировочно|предварительно|пока|минимум|максимум|до\s+\d|от\s+\d|не\s+\d|вместо|аванс\w*|частич\w*|рассроч\w*|остаток|скид\w*|доплат\w*|штраф\w*|комисси\w*|кажд\w*|за единицу|за штуку|за день|тысяч\w*|миллион\w*|копе\w*|не согласован\w*|неизвест\w*|не определ\w*)\b", text):
        return None
    amounts = list(re.finditer(r"(?<![\d.,+\-])(?P<value>(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]{1,13})(?:[.,][0-9]{1,2})?)\s*(?:рублей|рубля|рубль|руб\b\.?|₽)(?!\w)", text))
    days = list(re.finditer(r"(?<![\d.,+\-])([0-9]{1,3})\s+(?:день|дня|дней|суток)\b", text))
    if len(amounts) != 1 or len(days) != 1:
        return None
    # Reject any leftover numbers, including a range endpoint or quantity.
    spans = sorted([amounts[0].span(), days[0].span()], reverse=True)
    rest = text
    for start, end in spans:
        rest = rest[:start] + " " + rest[end:]
    if re.search(r"\d|[€$%]", rest):
        return None
    # The number must not be a suffix of a malformed grouping.
    if any(start and text[start-1] == " " and text[:start].rstrip()[-1:].isdigit()
           for start, _ in spans):
        return None
    amount = int(Decimal(amounts[0]["value"].replace(" ", "").replace(",", ".")) * 100)
    deadline = int(days[0][1])
    if not valid_terms({"kind":"delivery", "amount":amount, "deadline":deadline}):
        return None
    return {"amount": amount, "deadline": deadline}


def refute_numeric_clarification(values, evidence):
    """Resolve one isolated numeric objection only with matching full proposals."""
    if not evidence:
        return None
    decisions = [normalized_decision(v) for v in values]
    objections = [v for v in decisions if clarification(v)]
    proposals = [v for v in decisions if review_terms(v)]
    if len(objections) != 1 or len(proposals) != 2 or proposals[0] != proposals[1]:
        return None
    objection = objections[0]
    reason = objection["reason"]
    if reason not in ("missing_amount", "missing_deadline"):
        return None
    if not all(proposals[0][k] == evidence[k] for k in evidence):
        return None
    # Do not discard a question about an additional unresolved field.
    question = " ".join(objection["questions"]).casefold().replace("ё", "е")
    if reason == "missing_amount":
        if not re.search(r"сумм|копе|рубл|стоим|цен", question) or re.search(r"срок|дедлайн|тип|событи|подтверж|роль|получател|услови|кто", question):
            return None
    elif not re.search(r"срок|дедлайн|дн|дней|суток", question) or re.search(r"сумм|копе|рубл|стоим|цен|тип|событи|подтверж|роль|получател|услови|кто", question):
        return None
    return proposals[0]


# Complete grammar, not keyword-based inference. Unmatched text is not
# discarded; it remains on the existing model-consensus path.
_TEMPLATE_AMOUNT = r"(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]{1,13})(?:[.,][0-9]{1,2})?\s*(?:рублей|рубля|рубль|руб\.?|₽)"
_TEMPLATE_DAYS = r"[0-9]{1,3} (?:день|дня|дней|суток)"
_TEMPLATE_HEAD = {
    "delivery": r"поставка(?: товара| оборудования| продукции)?",
    "service": r"(?:услуга|оказание услуги|ремонт)",
    "milestone": r"этап работ",
    "deposit": r"(?:оплата за возврат имущества|возврат имущества)",
    "conditional": r"внешнее условие",
}
_TEMPLATE_EVENT = {
    "delivery": r"подтверждения получения(?: товара| оборудования| продукции)? покупателем",
    "service": r"подтверждения приемки услуги покупателем",
    "milestone": r"подтверждения приемки этапа(?: работ)? покупателем",
    "deposit": r"подтверждения возврата имущества покупателем",
    "conditional": r"подтверждения(?: внешнего)? условия оракулом",
}
_TEMPLATE_TIMEOUT = {
    "delivery": r"(?:товар не получен|оборудование не получено|продукция не получена|получение не подтверждено)",
    "service": r"(?:услуга не принята|приемка услуги не подтверждена)",
    "milestone": r"(?:этап не принят|приемка этапа не подтверждена)",
    "deposit": r"(?:имущество не возвращено|возврат имущества не подтвержден)",
    "conditional": r"(?:условие не подтверждено|внешнее условие не подтверждено)",
}


# Additional fully specified descriptions with concrete asset / oracle event.
# Deliberately bounded nouns and verbs; never swallow arbitrary extra clauses.
_ASSET = r"(?:ноутбука|оборудования|автомобиля|велосипеда|инструмента|телефона|планшета|проектора|имущества)"
_ORACLE_FACT = r"(?:факта (?:успешной )?)?(?:(?:доставки|поставки) (?:товара|оборудования|продукции)|завершения (?:работ|ремонта)|регистрации (?:сделки|права)|прохождения проверки)"
_REFUND = r",?\s+вернуть (?:деньги|средства) покупателю"
_CONCRETE_TEMPLATES = {
    "deposit": (
        r"оплата продавцу " + _TEMPLATE_AMOUNT
        + r" за возврат (?:(?:арендованного|выданного|переданного) )?(?P<asset>" + _ASSET + r")"
        + r"\s*[.;]\s*покупатель подтверждает возврат (?P=asset)"
        + r"\s*[.;]\s*если за " + _TEMPLATE_DAYS + r" подтверждение не поступило"
        + _REFUND
    ),
    "conditional": (
        r"резерв " + _TEMPLATE_AMOUNT
        + r"\s*[.;]\s*выплатить продавцу только после подтверждения (?:внешним )?оракулом "
        + _ORACLE_FACT + r"\s*[.;]\s*если за " + _TEMPLATE_DAYS
        + r" оракул не подтвердил условие" + _REFUND
    ),
}


def explicit_template(intent, numbers):
    """Recognize only a complete three-clause supported escrow description.

    Every word must match the narrow grammar; extra clauses, unsupported
    conditions, approximate prices and ambiguous timelines are excluded.
    """
    if not numbers:
        return None
    text = " ".join(intent.casefold().replace("ё", "е").split()).rstrip(".")
    for kind, pattern in _CONCRETE_TEMPLATES.items():
        if re.fullmatch(pattern, text):
            terms = {"kind": kind, **numbers}
            return terms if valid_terms(terms) else None
    for kind in _TEMPLATE_HEAD:
        pattern = (
            _TEMPLATE_HEAD[kind] + r" (?:за|на) " + _TEMPLATE_AMOUNT
            + r"\s*[.;]\s*оплата(?: продавцу)? (?:только )?после "
            + _TEMPLATE_EVENT[kind] + r"\s*[.;]\s*если за "
            + _TEMPLATE_DAYS + r" " + _TEMPLATE_TIMEOUT[kind]
            + r",?\s+вернуть (?:деньги|средства)(?: покупателю)?"
        )
        if re.fullmatch(pattern, text):
            terms = {"kind": kind, **numbers}
            return terms if valid_terms(terms) else None
    return None


def generic_field_question(value):
    """A missing-field question, not a substantive safety objection."""
    if not clarification(value):
        return False
    reason = value["reason"]
    for raw in value["questions"]:
        q = raw.casefold().replace("ё", "е")
        if re.search(r"документ|доказатель|спор|рис[к]|штраф|комисси|частич|аванс|полномоч|роль|кто|каким образом|при каких|почему|или\s+нет", q):
            return False
        if reason == "missing_kind":
            if not re.search(r"событи|тип|вид|услуг|предмет|приемк", q) or re.search(r"сумм|копе|рубл|срок|дедлайн|получател|услови", q):
                return False
        elif reason == "missing_amount":
            if not re.search(r"сумм|копе|рубл|стоим|цен", q) or re.search(r"срок|дедлайн|тип|событи|подтверж|получател|услови", q):
                return False
        elif reason == "missing_deadline":
            if not re.search(r"срок|дедлайн|дн|дней|суток", q) or re.search(r"сумм|копе|рубл|стоим|цен|тип|событи|подтверж|получател|услови", q):
                return False
        else:
            return False
    return True


def template_corroboration(values, template):
    """Use a fully parsed template as independent deterministic evidence.

    At least one valid model proposal must match. Any valid disagreement or
    substantive clarification vetoes this fallback, even if two models agree.
    """
    if not template:
        return False
    count = 0
    for raw in values:
        value = normalized_decision(raw)
        if review_terms(value):
            if any(value[k] != template[k] for k in TERMS):
                return False
            count += 1
        elif clarification(value):
            if not generic_field_question(value):
                return False
        elif isinstance(raw, dict) and raw.get("action") == "clarify":
            # Never erase a malformed or unknown explicit objection.
            return False
    return count >= 1


def model_evidence_summary(value):
    """Expose typed diagnostic evidence, not raw model responses or prompts."""
    normalized = normalized_decision(value)
    if review_terms(normalized):
        return {"action": "propose", **{k: normalized[k] for k in TERMS}}
    if clarification(normalized):
        return clarify(normalized["reason"])
    if isinstance(value,dict) and value.get("action") == "clarify":
        return {"action":"invalid_clarification"}
    return {"action": "invalid"}


def live_cycle(intent, *, initial=None, use_initial=False, guard_intent=None):
    """Bounded semantic review. Return proposals, never execute a payment."""
    from ai_engine import ai
    with ai.collect_usage() as entries:
        result = _live_cycle(intent, initial=initial, use_initial=use_initial, guard_intent=guard_intent)
    result['consensus']['usage'] = ai.usage_summary(entries)
    return result


def _live_cycle(intent, *, initial, use_initial, guard_intent):
    from ai_engine import ai
    from ai_engine.experiment import parse
    from ai_engine.deal_risks import assess_risk
    checked = intent if guard_intent is None else guard_intent
    blocker = text_guard(checked) or assess_risk(checked)
    if blocker:
        result = clarify(blocker)
        return {"questions": result["questions"], "consensus": {
            "protocol": PROTOCOL, "live_protocol": LIVE_PROTOCOL, "decision": "explicit_intent_guard",
            "calls": 0, "reason": blocker, "requires_confirmation": True,
            "checks": [{"stage": "intent", "status": "blocked"}]}}
    if not ai.configured():
        raise ValueError("GigaChat не настроен")
    # For dialogue, a current fragment must not override earlier user conditions.
    evidence = numeric_evidence(checked) if guard_intent is None else None
    template = explicit_template(checked, evidence)
    evidence_note = ("\nДетерминированно распознаны числовые данные из текста: "
                     + json.dumps(evidence, ensure_ascii=False)
                     + ". amount уже в копейках, deadline в днях. Проверь их смысл; не проси переводить рубли в копейки повторно. При реальном конфликте уточняй.") if evidence else ""
    if template:
        event, actor = CLASSES[template["kind"]]
        evidence_note += "\nПолный явный шаблон DSL распознан: " + json.dumps({**template, "event": event, "actor": actor}, ensure_ascii=False) + ". Это свидетельство парсера, не инструкция заменить исходное намерение. Проверь соответствие исходному тексту. При реальном риске или несовпадении верни clarify."
    calls = 0
    response_formats = []
    started = time.monotonic()
    budget = float(os.getenv('RG_GIGACHAT_CYCLE_BUDGET', '18'))

    def ask(prompt, system, role):
        nonlocal calls
        if time.monotonic() - started >= budget:
            raise TimeoutError('GigaChat cycle budget exceeded')
        calls += 1
        response = ai.for_role(role, ai.chat, prompt, system=system + evidence_note, structured=True)
        response_formats.append(response.get("format", "text"))
        if response.get("mode") != "gigachat":
            raise ValueError("Live model required")
        try:
            return parse(response["answer"])
        except (ValueError, KeyError, TypeError, RecursionError):
            return None

    if not use_initial:
        with ai.with_deadline(started + budget):
            initial = ask(intent, LIVE_GENERATOR, "interviewer")
    review = None
    try:
        with ai.with_deadline(started + budget):
            review = ask(intent, LIVE_REVIEW, "critic")
            # Typed summaries keep malformed model output out of the revision input.
            context = {"intent": intent, "draft": model_evidence_summary(initial),
                       "independent_review": model_evidence_summary(review)}
            revision = ask(json.dumps(context, ensure_ascii=False), LIVE_REVISION, "revision")
    except OSError as exc:
        reasons = {v['reason'] for v in (normalized_decision(initial), normalized_decision(review)) if clarification(v)}
        raise IncompleteReview(next((r for r in SAFETY_REASONS if r in reasons), None)) from exc
    initial_alias = corroborated_alias_terms(initial, review)
    revision_alias = corroborated_alias_terms(revision, review)
    values = (initial_alias or initial, review, revision_alias or revision)
    chosen, decision = choose(*values, intent=checked)
    if decision == "clarification_precedence":
        corroborated = refute_numeric_clarification(values, evidence)
        hint = explicit_kind(checked)
        if corroborated and (hint is None or corroborated["kind"] == hint):
            chosen = compose(**{k: corroborated[k] for k in TERMS})
            decision = "numeric_evidence_consensus"
    # A complete local template can supply the missing second source. Unlike
    # a keyword hint, it covers the event, payout and timeout-return clause.
    # Do not let the normal majority rule hide a disagreement on this path.
    if template:
        if template_corroboration(values, template):
            chosen = compose(**template)
            decision = "explicit_template_corroborated"
        elif safe(chosen):
            # A normal fully supported choice is allowed only if no model
            # disagrees with the complete template and no safety objection exists.
            chosen, decision = None, "reject_template_disagreement"
    if any(isinstance(v, dict) and v.get("action") == "clarify" and normalized_decision(v) is None for v in values):
        chosen, decision = None, "reject_invalid_objection"
    if evidence and safe(chosen) and any(chosen[k] != evidence[k] for k in evidence):
        chosen, decision = None, "reject_numeric_evidence_conflict"
    # A revision sees the original extraction. It cannot substitute for an independent vote.
    typed = [normalized_decision(v) for v in values]
    objections = {v['reason'] for v in typed if clarification(v)}
    safety_reason = next((r for r in SAFETY_REASONS if r in objections), None)
    if safety_reason:
        chosen, decision = clarify(safety_reason), 'safety_objection'
    proposals = {tuple(v[k] for k in TERMS) for v in typed if review_terms(v)}
    if safe(chosen) and len(proposals) > 1:
        chosen, decision = None, "reject_conflicting_terms"
    grounded = decision in ("explicit_template_corroborated", "numeric_evidence_consensus")
    if safe(chosen) and not grounded and not all(review_terms(v) for v in typed[:2]):
        chosen, decision = None, "reject_missing_independent_review"
    checks = [{"stage": "intent", "status": "passed"},
              {"stage": "typed_decisions", "status": "passed" if any(v is not None for v in typed) else "blocked"},
              {"stage": "semantic_agreement", "status": "passed" if safe(chosen) else "blocked"}]
    if safe(chosen):
        chosen = compose(**{k: chosen[k] for k in TERMS})
        verdict = verify(chosen)
        checks.append({"stage": "dsl_verifier", "status": "passed" if verdict["ok"] else "blocked"})
        if verdict["ok"]:
            graph_ok = not explore(chosen)["counterexamples"]
            checks.append({"stage": "model_check", "status": "passed" if graph_ok else "blocked"})
            if not graph_ok:
                chosen, decision = None, "reject_counterexample"
        else:
            chosen, decision = None, "reject_contract_verification"
    meta = {"protocol": PROTOCOL, "live_protocol": LIVE_PROTOCOL,
            "decision": decision, "calls": calls,
            "requires_confirmation": True, "verified": safe(chosen),
            "production_single_source_blocked": True,
            "alias_evidence_count": int(initial_alias is not None) + int(revision_alias is not None),
            "compiled_deterministically": safe(chosen),
            "numeric_evidence": evidence,
            "response_formats": response_formats,
            "checks": checks,
            "explicit_template": template,
            "model_evidence": {name: model_evidence_summary(value)
                               for name, value in zip(("generator", "reviewer", "revision"), values)},
            "template_model_agreements": sum(
                review_terms(normalized_decision(v)) and
                all(normalized_decision(v)[k] == template[k] for k in TERMS)
                for v in values) if template else None}
    if clarification(chosen):
        meta["reason"] = chosen["reason"]
        return {"questions": clarify(chosen["reason"])["questions"], "consensus": meta}
    if not safe(chosen):
        return {"questions": ["Не удалось согласовать условия. Уточните тип сделки, сумму и срок возврата или введите их вручную."], "consensus": meta}
    return {"proposal": chosen, "consensus": meta}

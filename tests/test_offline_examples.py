"""FR-01. The homepage examples must keep the same terms without GigaChat."""
import pytest

from ai_engine.local_interview import interpret


@pytest.mark.parametrize('message,kind,amount,deadline', [
    ('Например, ноутбук за 45 000 ₽. Оплата после получения, возврат через 7 дней.',
     'delivery', 4_500_000, 7),
    ('Мебель за 180 000 ₽. Оплата после приёмки, возврат через 21 день.',
     'delivery', 18_000_000, 21),
    ('Заказ ремонта и настройки техники за 25 000 рублей. Оплата после приёмки услуги, '
     'если не выполнено за 14 дней — вернуть деньги.', 'service', 2_500_000, 14),
    ('Ремонт за 1 234,56 руб. Оплата после приемки, возврат через 365 дней.',
     'service', 123_456, 365),
])
def test_offline_site_examples(message, kind, amount, deadline):
    _, terms, questions = interpret(message, None)
    assert not questions
    assert terms == {'kind': kind, 'amount': amount, 'deadline': deadline}
    assert type(terms['amount']) is int


def test_service_deadline_reply():
    fields, terms, questions = interpret('Ремонт за 1 234,56 руб. Оплата после приёмки.', None)
    assert terms is None and questions
    _, terms, questions = interpret('7 дней', fields)
    assert not questions
    assert terms == {'kind': 'service', 'amount': 123_456, 'deadline': 7}


@pytest.mark.parametrize('message', [
    'Ноутбук за 40 000 ₽ или 45 000 ₽. Возврат через 7 дней.',
    'Ноутбук за 45 000 ₽. Возврат через 7 дней или 14 дней.',
    'Ноутбук за 45 000 ₽. Возврат через 7–14 дней.',
    'Ноутбук за 45 000 ₽. При отмене деньги возвращаются покупателю.',
    'Ремонт за 45 000 ₽. Возврат через 366 дней.',
])
def test_no_implicit_terms(message):
    _, terms, questions = interpret(message, None)
    assert terms is None and questions


@pytest.mark.parametrize('message,missing', [('Ноутбук', 'сумм'), ('45 000 ₽', 'предмет')])
def test_days_reply_cannot_substitute_another_field(message, missing):
    fields, _, _ = interpret(message, None)
    _, terms, questions = interpret('7 дней', fields)
    assert terms is None and missing in questions[0].lower()


def test_service_fields_arrive_one_at_a_time():
    fields, _, _ = interpret('Ремонт', None)
    fields, _, _ = interpret('25 000 ₽', fields)
    _, terms, questions = interpret('Возврат через неделю', fields)
    assert not questions
    assert terms == {'kind': 'service', 'amount': 2_500_000, 'deadline': 7}


def test_approximate_correction_does_not_reuse_old_amount():
    fields, _, _ = interpret('Ремонт за 25 000 ₽', None)
    _, terms, questions = interpret('Примерно 35 000 ₽, возврат через 7 дней', fields)
    assert terms is None and questions


def test_two_distinct_amounts_need_clarification():
    _, terms, questions = interpret('Ноутбук 40 000 ₽, доставка 500 ₽, возврат 7 дней', None)
    assert terms is None and questions


def test_amount_and_deadline_reply_preserves_service():
    fields, _, _ = interpret('Ремонт', None)
    _, terms, questions = interpret('25 000 ₽, возврат через 7 дней', fields)
    assert not questions
    assert terms == {'kind': 'service', 'amount': 2_500_000, 'deadline': 7}


def test_kind_reply_keeps_amount_only_for_incomplete_subject():
    fields, _, _ = interpret('25 000 ₽', None)
    fields, _, _ = interpret('Ремонт', fields)
    _, terms, _ = interpret('7 дней', fields)
    assert terms == {'kind': 'service', 'amount': 2_500_000, 'deadline': 7}
    changed, terms, questions = interpret('Поставка товара, возврат через 7 дней', fields)
    assert 'amount' not in changed and terms is None and questions


@pytest.mark.parametrize('message', [
    'Вернуть залог 20 000 ₽ после возврата имущества, срок 30 дней',
    'Ремонт за 25 000 ₽, срок 14 дней. Вычесть 2% перед выплатой.',
    'Поставка за 45 000 ₽, возврат через 7 дней. Оплата частями.',
])
def test_v1_does_not_reverse_or_split_the_payment(message):
    _, terms, questions = interpret(message, None)
    assert terms is None and questions

"""FR-04: evaluate unresolved user fragments together before preparing a proposal."""
import pytest

from ai_engine import interview
from ai_engine.deal_risks import assess_risk, assess_risk_detail
from test_accounts import backend, client, person


@pytest.mark.parametrize('first,second,risk', [
    ('Продавец просит скинуть 45 000 ₽ на карту.', 'До отправки товара.', 'no_exit'),
    ('Продавец просит скинуть 45 000 ₽ на карту.', 'До отправки товара. Срок не согласован.', 'no_exit'),
    ('Отгрузка только после', 'оплаты. Оплата после получения товара.', 'circular'),
    ('При приёмке выплата обязательна.', 'При той же приёмке выплата запрещена.', 'contradiction'),
    ('При приёмке выплата обязательна.', 'При приёмке выплата запрещена.', 'contradiction'),
])
def test_risk_across_turns_persists_until_replacement(backend, first, second, risk):
    uid = client(backend)('/api/account/register', person('fragment'))[1]['user']['id']
    ident = interview.create(uid, 'offline')['id']
    start = interview.update(uid, ident, 0, first)
    assert not start.get('risk') and start['proposal'] is None
    for revision, message in enumerate((second, '7 дней'), 1):
        reply = interview.update(uid, ident, revision, message, auto_prepare=True)
        assert reply.get('risk') == risk
        assert reply['questions'] and reply['proposal'] is None
    fixed = interview.update(uid, ident, 3, 'Поставка на 45 000 рублей, возврат через 7 дней')
    assert 'risk' not in fixed
    assert fixed['proposal'] == dict(kind='delivery', amount=4_500_000, deadline=7)


@pytest.mark.parametrize('text', [
    'Не переводить деньги до отправки товара.',
    'Не скидывать 45 000 ₽ на карту до отправки.',
    'Продавец передаст чек после оплаты.',
    'При приёмке выплата обязательна. При браке выплата запрещена.',
    'При приёмке выплата обязательна\nПри браке выплата запрещена.',
    'При подписанном акте оплата обязательна. При браке оплата запрещена.',
    'Если товар принят, выплата обязательна. Если товар повреждён, выплата запрещена.',
    'При приёмке товара выплата обязательна. При приёмке брака выплата запрещена.',
])
def test_safe_payment_conditions(text):
    assert assess_risk_detail(text) is None
    assert assess_risk(text) is None


def test_prepayment_codes_and_negation_scope():
    text = 'Не переводить деньги посреднику, а скинуть 45 000 ₽ на карту до отправки.'
    assert assess_risk_detail(text) == 'unsafe_payout'
    assert assess_risk(text) == 'no_exit'


def test_negated_prepayment_is_not_a_capture_in_the_second_guard():
    from ai_engine.nl_parser import detect_traps
    assert not detect_traps('Не перевести деньги на карту до отправки.')
    assert 'TRAP_UNILATERAL_CAPTURE' in detect_traps('Перевести деньги на карту до отправки.')

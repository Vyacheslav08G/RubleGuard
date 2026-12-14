"""H-5. The advanced form must not silently discard conditions from its description."""
import pytest

from test_accounts import backend, client


DELIVERY = 'Поставка на 45 000 рублей, возврат через 7 дней'


@pytest.mark.parametrize('kind,amount,deadline,intent', [
    pytest.param('delivery', 4_500_001, 7, None, id='no-intent-kopecks'),
    pytest.param('delivery', 4_500_001, 7, 'Поставка на 45 000,01 ₽, возврат через 7 дней', id='exact-kopecks'),
    pytest.param('deposit', 2_000_000, 30, 'Оплатить продавцу 20000 рублей после возврата имущества, срок 30 дней', id='asset-return-example'),
    pytest.param('delivery', 4_500_000, 7, DELIVERY, id='matching-terms'),
    pytest.param('delivery', 1_500_000, 7, 'Оплатить 15000 рублей после получения товара, срок возврата 7 дней', id='delivery-example'),
    pytest.param('service', 4_500_000, 14, 'Оплатить 45000 рублей после приемки услуги, срок 14 дней', id='service-example'),
    pytest.param('delivery', 15_000_000, 7, 'Оплата после получения товара', id='delivery-template'),
    pytest.param('service', 4_500_000, 14, 'Оплата после приёмки услуги', id='service-template'),
    pytest.param('deposit', 2_000_000, 30, 'Расчёт после возврата имущества', id='deposit-template'),
    pytest.param('milestone', 8_000_000, 21, 'Оплата после приёмки этапа работ', id='milestone-template'),
    pytest.param('conditional', 3_000_000, 10, 'Оплата после подтверждения внешнего условия', id='condition-template'),
])
def test_compose_preserves_form_terms(backend, kind, amount, deadline, intent):
    terms = {'kind': kind, 'amount': amount, 'deadline': deadline}
    payload = terms if intent is None else dict(terms, intent=intent)
    status, contract, _ = client(backend)('/api/compose', payload)
    assert status == 200, contract
    assert {key: contract[key] for key in terms} == terms
    assert type(contract['amount']) is int
    assert contract['rules']


@pytest.mark.parametrize('intent,overrides', [
    pytest.param(DELIVERY, {'amount': 4_500_001}, id='kopeck-mismatch'),
    pytest.param('Поставка на 45 000 рублей, возврат через 3 или 7 дней', {}, id='two-deadlines'),
    pytest.param('Поставка на 45 000 рублей, возврат через 0 дней', {}, id='zero-days'),
    pytest.param('Поставка на 40 000–45 000 ₽, срок 7 дней', {}, id='price-range'),
    pytest.param('Поставка на 45 000 рублей, условие выплаты определим позже', {}, id='unresolved'),
    pytest.param(DELIVERY, {'deadline': 8}, id='deadline-mismatch'),
    pytest.param(DELIVERY, {'kind': 'service'}, id='kind-mismatch'),
    pytest.param('Оплата после приёмки услуги', {}, id='template-kind-mismatch'),
    pytest.param('скинуть 45 000 ₽ на карту до отправки', {}, id='unsafe-prepayment'),
    pytest.param('Условие выплаты определим позднее', {}, id='unknown-condition'),
    pytest.param(DELIVERY + '. При задержке удержать комиссию.', {}, id='unmodeled-fee'),
    pytest.param('Поставка на 45 000 рублей или 50 000 рублей, возврат через 7 дней', {}, id='two-amounts'),
    # DSL v1 pays the seller on asset return. It cannot promise a refund to the renter.
    pytest.param('Вернуть залог 20000 рублей после возврата имущества, срок 30 дней',
                 {'kind': 'deposit', 'amount': 2_000_000, 'deadline': 30}, id='refundable-deposit'),
])
def test_compose_rejects_unrepresented_intent(backend, intent, overrides):
    payload = {'kind': 'delivery', 'amount': 4_500_000, 'deadline': 7, 'intent': intent, **overrides}
    status, reply, _ = client(backend)('/api/compose', payload)
    assert status == 422, reply
    assert reply['error'] and 'rules' not in reply

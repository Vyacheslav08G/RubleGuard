import pytest

from ai_engine import document_evidence as evidence


def inspect(text):
    return evidence.inspect(evidence.normalize(text + '\nСрок возврата 14 дней.'))


@pytest.mark.parametrize('separator', ['\n', '; '])
@pytest.mark.parametrize('total,valid', [('10 000', True), ('5 000', False)])
def test_total_is_not_an_extra_stage(separator, total, valid):
    result = inspect(separator.join([
        'Этап 1: 5 000 рублей', 'Этап 2: 5 000 рублей', f'Итого: {total} рублей',
    ]))
    assert result['stages'] == [500_000, 500_000]
    assert result['stage_sum'] == 1_000_000
    assert result['amount'][-1] == {
        'value': 1_000_000 if valid else 500_000, 'line': 3 if separator == '\n' else 1,
        'quote': f'{total} рублей',
    }
    assert bool(result['issues']) is not valid
    assert evidence.matches({'kind': 'milestone', 'amount': 1_000_000, 'deadline': 14}, result) is valid


def test_total_before_unequal_stages_and_repeat():
    result = inspect('Цена 3 000 рублей. Этап 1: 1 000 рублей. Транш 2: 2 000 рублей.\nИтого 3 000 рублей.')
    assert result['stages'] == [100_000, 200_000]
    assert result['stage_sum'] == 300_000
    assert not result['issues']


@pytest.mark.parametrize('text', [
    'Договор № 12-34 от 2026-12-10. Цена 5 000 рублей.',
    'Договор № А-34 от 10.12.2026. Сумма платежа 5 000 рублей после приёмки этапа.',
    'Цена 5 000 рублей. Итого 5 000 рублей.',
])
def test_simple_payment_with_metadata(text):
    result = inspect(text)
    assert not result['issues']
    assert evidence.matches({'kind': 'delivery', 'amount': 500_000, 'deadline': 14}, result)


@pytest.mark.parametrize('text', [
    '2 этапа по 5 000 рублей.',
    'Этап 1: 5 000 рублей. Этап 2: 0 рублей.',
    'Этап 1: 5 000 рублей. Этап 2: по договорённости.',
    'Этап № 10-20 рублей. Итого 5 000 рублей.',
    'Три транша по 5 000 рублей.',
    'Поставка на 5 000 рублей. Дополнительно № 10-20 рублей.',
    'Договор № 12-34. Поставка на 5 000 рублей за 5–7 дней.',
    'Поставка на 5 000 рублей с 2026-12-10 — 2026-12-20.',
    'Поставка на 5 000 рублей с 10.12.2026 до 20.12.2026.',
    'Поставка на 5 000 рублей с 10.12.2026 по 20.12.2026.',
    'Договор от 2026-02-31 на 5 000 рублей.',
    'Договор от 31.02.2026 на 5 000 рублей.',
])
def test_ambiguous_or_impossible_metadata_requires_review(text):
    result = inspect(text)
    assert result['issues']
    assert not evidence.matches({'kind': 'delivery', 'amount': 500_000, 'deadline': 14}, result)


def test_dash_after_stage_number_is_not_a_range():
    result = inspect('Этап 1 — 3 000 рублей. Этап 2 — 3 000 рублей.')
    assert result['stage_sum'] == 600_000
    assert not result['issues']

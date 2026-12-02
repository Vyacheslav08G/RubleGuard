import pytest

from ai_engine.local_interview import interpret


@pytest.mark.parametrize(('spoken', 'rubles', 'days'), [
    ('Сто пятьдесят тысяч', 150000, 'семь'),
    ('150 тысяч', 150000, 'семь'),
    ('Две тысячи сто двадцать один', 2121, 'семь'),
    ('Один миллион триста тысяч семьсот один', 1300701, 'семь'),
])
def test_dictated_deal(spoken, rubles, days):
    _, terms, _ = interpret(f'Поставка на {spoken} рублей, возврат через {days} дней.', {})
    assert terms == {'kind': 'delivery', 'amount': rubles * 100, 'deadline': 7}


@pytest.mark.parametrize('words', ['пять шесть', 'сто сто', 'двадцать одиннадцать', 'два миллиона миллион', 'минус пять', 'пять или шесть'])
def test_ambiguous_or_invalid_voice_amount_requires_clarification(words):
    fields, terms, questions = interpret(f'Поставка на {words} рублей', {})
    assert not fields and not terms and questions


def test_dictated_followup_preserves_kopecks():
    fields, _, _ = interpret('Поставка на 150 000,25 рублей.', {})
    _, terms, _ = interpret('Двадцать один день!', fields)
    assert terms == {'kind': 'delivery', 'amount': 15000025, 'deadline': 21}

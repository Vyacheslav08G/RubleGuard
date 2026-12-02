"""Normalize unambiguous Russian cardinal numbers before offline interview parsing."""
import re

SMALL = {word: n for n, word in enumerate((
    'ноль один два три четыре пять шесть семь восемь девять десять '
    'одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать '
    'семнадцать восемнадцать девятнадцать').split())}
SMALL.update({'одна': 1, 'две': 2})
TENS = dict(zip('двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто'.split(),
                range(20, 100, 10)))
HUNDREDS = dict(zip('сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот'.split(),
                    range(100, 1000, 100)))
SCALES = {word: scale for scale, forms in [
    (10**3, 'тысяча тысячи тысяч тысячу'),
    (10**6, 'миллион миллиона миллионов'),
    (10**9, 'миллиард миллиарда миллиардов'),
    (10**12, 'триллион триллиона триллионов'),
] for word in forms.split()}
WORDS = '|'.join(SMALL | TENS | HUNDREDS | SCALES)
TOKEN = r'(?:' + WORDS + r'|[0-9]+)'
BEFORE_UNIT = re.compile(r'(?<![\w.,])' + TOKEN + r'(?: ' + TOKEN + r')*(?= (?:руб|день|дня|дней|₽))')


def group(words):
    """Parse one group of 1–999, rejecting repeated or unordered components."""
    if len(words) == 1 and words[0].isascii() and words[0].isdigit():
        return int(words[0]) if len(words[0]) <= 3 else None
    total = 0
    if words and words[0] in HUNDREDS:
        total = HUNDREDS[words[0]]
        words = words[1:]
    if words and words[0] in TENS:
        total += TENS[words[0]]
        words = words[1:]
        if words and SMALL.get(words[0], 10) >= 10:
            return None
    if words and words[0] in SMALL and SMALL[words[0]] > 0:
        total += SMALL[words[0]]
        words = words[1:]
    return total if total and not words else None


def replace_number(match):
    words = match[0].split()
    if all(word.isdigit() for word in words):
        return match[0]  # Preserve written amounts, including their grouping.
    total, previous_scale, chunk = 0, float('inf'), []
    for word in words:
        if word not in SCALES:
            chunk.append(word)
            continue
        scale = SCALES[word]
        count = group(chunk) if chunk else (1 if not total else None)
        if count is None or scale >= previous_scale:
            return match[0]
        total += count * scale
        previous_scale, chunk = scale, []
    tail = group(chunk) if chunk else 0
    return str(total + tail) if tail is not None else match[0]


def normalize(text):
    return BEFORE_UNIT.sub(replace_number, text)

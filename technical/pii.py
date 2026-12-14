"""Sanitization of sensitive personal data (PII) and bank requisites before DB/LLM."""
from __future__ import annotations

import re
from typing import Any

_SEP = r'[ \t\u00a0\u202f\u2007\u2011\-]'
_SNILS_SEP = r'[ \t\u00a0\u202f\u2007\u2011_\-]'

# Context patterns and strict format checks so ordinary ruble amounts, dates and IDs never false-positive.
_CARD_CONTEXT = re.compile(
    rf'(?P<prefix>(?:карт[аеуы]?|pan|номер\s+карты)\s*(?:№|номер|:)?\s*)(?P<num>(?:\d{_SEP}?){{15}}\d)(?!\d)',
    re.I,
)
_CARD_GROUPED = re.compile(rf'(?<!\d)(\d{{4}}{_SEP}\d{{4}}{_SEP}\d{{4}}{_SEP}\d{{4}})(?!\d)')
_CARD_PLAIN16 = re.compile(r'(?<!\d)(\d{16})(?!\d)')
_BANK_ACCT = re.compile(rf'(?<!\d)((?:40[78]|423|301)(?:{_SEP}?\d){{17}})(?!\d)')
_SNILS = re.compile(
    rf'(?:(?P<prefix>снилс["\s\u00a0\u202f_-]*(?:(?:№|:|номер)["\s\u00a0\u202f_-]*)?)\d{{3}}{_SNILS_SEP}?\d{{3}}{_SNILS_SEP}?\d{{3}}{_SNILS_SEP}?\d{{2}}'
    rf'|(?<!\d)\d{{3}}-\d{{3}}-\d{{3}}{_SEP}\d{{2}})(?!\d)',
    re.I,
)
_PASSPORT_CONTEXT = re.compile(
    rf'(?P<prefix>(?:паспорт(?:[\s_]*рф)?|серия\s+и\s+номер|сери[яи])[\s_]*(?:[№:][\s_]*)?)'
    rf'(?P<num>\d{{2}}{_SNILS_SEP}?\d{{2}}[\s\u00a0\u202f_]*(?:№[\s\u00a0\u202f]*)?\d{{6}})(?!\d)',
    re.I,
)
_PASSPORT_STRICT = re.compile(r'(?<!\d)(\d{2}[ \u00a0\u202f]\d{2}[ \u00a0\u202f]\d{6})(?!\d)')


def luhn_valid(digits: str) -> bool:
    """Return True when 13-19 digits pass Luhn check."""
    if not digits.isdigit() or not 13 <= len(digits) <= 19:
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        d = int(ch)
        if idx % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def sanitize_text(text: str) -> tuple[str, list[str]]:
    """Mask bank cards, bank accounts, Russian passports and SNILS in text.

    Returns (sanitized_text, sorted_unique_categories).
    """
    if not isinstance(text, str) or not text:
        return text, []

    found: set[str] = set()
    out = text

    def _mask_acct(match: re.Match[str]) -> str:
        digits = re.sub(r'\D', '', match.group(1))
        if len(digits) == 20:
            found.add('bank_account')
            return '[СЧЁТ_СКРЫТ]'
        return match.group(0)

    out = _BANK_ACCT.sub(_mask_acct, out)

    def _mask_card_ctx(match: re.Match[str]) -> str:
        digits = re.sub(r'\D', '', match.group('num'))
        if len(digits) == 16:
            found.add('card')
            return match.group('prefix') + '[КАРТА_СКРЫТА]'
        return match.group(0)

    out = _CARD_CONTEXT.sub(_mask_card_ctx, out)

    def _mask_card_num(match: re.Match[str]) -> str:
        digits = re.sub(r'\D', '', match.group(1))
        if luhn_valid(digits):
            found.add('card')
            return '[КАРТА_СКРЫТА]'
        return match.group(0)

    out = _CARD_GROUPED.sub(_mask_card_num, out)
    out = _CARD_PLAIN16.sub(_mask_card_num, out)

    def _mask_snils(match: re.Match[str]) -> str:
        found.add('snils')
        return (match.group('prefix') or '') + '[СНИЛС_СКРЫТ]'

    out = _SNILS.sub(_mask_snils, out)

    def _mask_passport_ctx(match: re.Match[str]) -> str:
        found.add('passport')
        return match.group('prefix') + '[ПАСПОРТ_СКРЫТ]'

    out = _PASSPORT_CONTEXT.sub(_mask_passport_ctx, out)

    def _mask_passport_strict(match: re.Match[str]) -> str:
        found.add('passport')
        return '[ПАСПОРТ_СКРЫТ]'

    out = _PASSPORT_STRICT.sub(_mask_passport_strict, out)

    return out, sorted(found)


def sanitize_payload(obj: Any) -> tuple[Any, list[str]]:
    """Recursively sanitize all strings in a JSON-compatible Python object."""
    warnings: set[str] = set()

    def _walk(val: Any) -> Any:
        if isinstance(val, str):
            clean, found = sanitize_text(val)
            warnings.update(found)
            return clean
        if isinstance(val, list):
            return [_walk(item) for item in val]
        if isinstance(val, tuple):
            return tuple(_walk(item) for item in val)
        if isinstance(val, dict):
            return {k: _walk(v) for k, v in val.items()}
        return val

    return _walk(obj), sorted(warnings)

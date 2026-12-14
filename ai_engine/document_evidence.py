"""Conservative source evidence for textual payment contracts.
No defaults, rounding, silent currency conversion or inferred calendar dates.
"""
import re
import unicodedata
from datetime import date
from decimal import Decimal
from technical.engine import valid_terms
from ai_engine.nl_parser import has_active_fee_or_penalty

AMOUNT=re.compile(r'(?<![\w.,+\-])(?P<n>(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]{1,13})(?:[.,][0-9]{1,2})?) *' 
                  r'(?:цифровых\s+рублей|цифровых\s+рубля|рублей|рубля|рубль|руб\b\.?|₽)(?!\w)',re.I)
DAYS=re.compile(r'(?<![\w.,+\-])(?P<n>[0-9]{1,3}) +(?P<unit>день|дня|дней|сутки|суток|неделя|недели|недель|неделю)\b',re.I)
UNSUPPORTED=re.compile(r'[$€]|\b(?:usd|eur|доллар\w*|евро|аванс\w*|рассроч\w*|частич\w*|предоплат\w*|остаток|доплат\w*|календарн\w* дат\w*|рабоч\w* дн\w*|рабоч\w* ден\w*|банковск\w* дн\w*|примерно|около|ориентировочно|минимум|максимум|не менее|не более|от \d|до \d)\b',re.I)
_DOC_META_RE=re.compile(r'\b\d{4}-\d{2}-\d{2}\b|\b\d{2}\.\d{2}\.\d{4}\b|№\s*[0-9A-Za-zА-Яа-я]+(?:-[0-9A-Za-zА-Яа-я]+)+')
_UNIT_RE=re.compile(r'\s*(?:цифров\w*|руб\w*|₽|день|дня|дней|сут\w*|недел\w*)',re.I)
_STAGE_RATE_RE=re.compile(r'\b(?:этап|транш)(?:а|ы|и|ей|ов)\s+по\s+\d',re.I)
_STAGE_LINE_RE=re.compile(r'\b(?:этап|транш) *(?:(?:№ *)?\d+ *)?(?::|(?<=\d)\.|[-–—](?= ))',re.I)
RANGE=re.compile(r'\d\s*(?:[-–—]|\bили\b|\bлибо\b|\bдо\b|\bпо\b)\s*\d',re.I)

def normalize(text):
    # Preserve line boundaries and source wording; normalize only typography.
    text=unicodedata.normalize('NFC',text).replace('\r\n','\n').replace('\r','\n').replace('\f','\n')
    text=text.replace('\u00a0',' ').replace('\u202f',' ').replace('\u2007',' ')
    if any((unicodedata.category(c) in ('Cc','Cf','Cs') and c not in '\n\t') or c=='\ufffd' for c in text):
        raise ValueError('Unreadable or hidden characters')
    return '\n'.join(re.sub(r'[ \t]+',' ',line).strip() for line in text.split('\n')).strip()

def _mask_metadata(match):
    if _UNIT_RE.match(match.string,match.end()):
        return match[0]  # A monetary or deadline range is not a document number.
    if match[0].startswith('№'):
        return ' '
    raw=match[0]
    if '.' in raw:
        raw='-'.join(reversed(raw.split('.')))
    # Keep a numeric endpoint so a range between two dates stays visible.
    return date.fromisoformat(raw).strftime('%Y%m%d')

def inspect(text):
    amounts=[];deadlines=[];issues=[];stage_amounts=[]
    non_stage=set()
    for number,line in enumerate(text.splitlines(),1):
        previous_end=0
        for match in AMOUNT.finditer(line):
            # Reject a suffix of an invalid digit grouping, e.g. "1 00 рублей".
            if match.start() and line[:match.start()].rstrip()[-1:].isdigit():
                issues.append('Некорректная запись суммы.');continue
            n=int(Decimal(match['n'].replace(' ','').replace(',','.'))*100)
            entry={'value':n,'line':number,'quote':match[0]}
            amounts.append(entry)
            # A stage label applies to the following amount only, even in a single-line contract.
            if _STAGE_LINE_RE.search(line,previous_end,match.start()):
                stage_amounts.append(n)
            else:
                non_stage.add(n)
            previous_end=match.end()
        for match in DAYS.finditer(line):
            n=int(match['n'])*(7 if match['unit'].lower().startswith('недел') else 1)
            deadlines.append({'value':n,'line':number,'quote':match[0]})
    stage_sum = sum(stage_amounts) if len(stage_amounts) >= 2 else None
    amount_values = non_stage | ({stage_sum} if stage_sum is not None else set(stage_amounts))
    for key,values,label in [('amount',amount_values,'сумма'),('deadline',{x['value'] for x in deadlines},'срок')]:
        if len(values)!=1:issues.append('Не найдена однозначная '+label+' сделки.')
        elif not (1<=next(iter(values))<=(100_000_000_000_000 if key=='amount' else 365)):
            issues.append('Недопустимый диапазон: '+label+'.')
    try:
        stripped_meta=_DOC_META_RE.sub(_mask_metadata,text)
    except ValueError:
        issues.append('Некорректная дата в документе.')
        stripped_meta=text
    # A dash separating the label from its amount is not an amount range.
    stripped_meta,stage_count=_STAGE_LINE_RE.subn(' ',stripped_meta)
    if stage_count!=len(stage_amounts) or 0 in stage_amounts:
        issues.append('Уточните сумму каждого этапа.')
    if UNSUPPORTED.search(stripped_meta) or RANGE.search(stripped_meta) or _STAGE_RATE_RE.search(text) or has_active_fee_or_penalty(stripped_meta):
        issues.append('В документе есть неоднозначные или дополнительные условия, не поддерживаемые простой моделью DSL. Уточните их отдельно.')
    return {'amount':amounts[:30],'deadline':deadlines[:30],'stages':stage_amounts,'stage_sum':stage_sum,'issues':list(dict.fromkeys(issues))}

def matches(proposal,evidence):
    if not valid_terms(proposal) or evidence['issues']:return False
    expected_amount = {evidence['stage_sum']} if evidence.get('stage_sum') else {x['value'] for x in evidence['amount']}
    return expected_amount == {proposal['amount']} and {x['value'] for x in evidence['deadline']} == {proposal['deadline']}

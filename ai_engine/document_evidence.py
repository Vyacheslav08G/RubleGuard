"""Conservative source evidence for textual payment contracts.
No defaults, rounding, silent currency conversion or inferred calendar dates.
"""
import re
import unicodedata
from decimal import Decimal
from technical.engine import valid_terms

AMOUNT=re.compile(r'(?<![\w.,+\-])(?P<n>(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]{1,13})(?:[.,][0-9]{1,2})?) *' 
                  r'(?:рублей|рубля|рубль|руб\b\.?|₽)(?!\w)',re.I)
DAYS=re.compile(r'(?<![\w.,+\-])(?P<n>[0-9]{1,3}) +(?P<unit>день|дня|дней|сутки|суток|неделя|недели|недель|неделю)\b',re.I)
UNSUPPORTED=re.compile(r'[$€%]|\b(?:usd|eur|доллар\w*|евро|аванс\w*|рассроч\w*|частич\w*|штраф\w*|пеня|пени|комисси\w*|процент\w*|предоплат\w*|остаток|скид\w*|доплат\w*|тысяч\w*|миллион\w*|календарн\w* дат\w*|рабоч\w* дн\w*|рабоч\w* ден\w*|банковск\w* дн\w*|месяц\w*|примерно|около|ориентировочно|минимум|максимум|не менее|не более|от \d|до \d)\b',re.I)
RANGE=re.compile(r'\d\s*(?:[-–—]|\bили\b|\bлибо\b|\bдо\b)\s*\d',re.I)

def normalize(text):
    # Preserve line boundaries and source wording; normalize only typography.
    text=unicodedata.normalize('NFC',text).replace('\r\n','\n').replace('\r','\n').replace('\f','\n')
    text=text.replace('\u00a0',' ').replace('\u202f',' ').replace('\u2007',' ')
    if any((unicodedata.category(c) in ('Cc','Cf','Cs') and c not in '\n\t') or c=='\ufffd' for c in text):
        raise ValueError('Unreadable or hidden characters')
    return '\n'.join(re.sub(r'[ \t]+',' ',line).strip() for line in text.split('\n')).strip()

def inspect(text):
    amounts=[];deadlines=[];issues=[]
    for number,line in enumerate(text.splitlines(),1):
        for match in AMOUNT.finditer(line):
            # Reject a suffix of an invalid digit grouping, e.g. "1 00 рублей".
            if match.start() and line[:match.start()].rstrip()[-1:].isdigit():
                issues.append('Некорректная запись суммы.');continue
            n=int(Decimal(match['n'].replace(' ','').replace(',','.'))*100)
            amounts.append({'value':n,'line':number,'quote':match[0]})
        for match in DAYS.finditer(line):
            n=int(match['n'])*(7 if match['unit'].lower().startswith('недел') else 1)
            deadlines.append({'value':n,'line':number,'quote':match[0]})
    for key,items,label in [('amount',amounts,'сумма'),('deadline',deadlines,'срок')]:
        values={x['value'] for x in items}
        if len(values)!=1:issues.append('Не найдена однозначная '+label+' сделки.')
        elif not (1<=next(iter(values))<=(100_000_000_000_000 if key=='amount' else 365)):
            issues.append('Недопустимый диапазон: '+label+'.')
    if UNSUPPORTED.search(text) or RANGE.search(text):
        issues.append('В документе есть неоднозначные или дополнительные условия, не поддерживаемые простой моделью DSL. Уточните их отдельно.')
    return {'amount':amounts[:30],'deadline':deadlines[:30],'issues':list(dict.fromkeys(issues))}

def matches(proposal,evidence):
    if not valid_terms(proposal) or evidence['issues']:return False
    return all({x['value'] for x in evidence[k]}=={proposal[k]} for k in ('amount','deadline'))

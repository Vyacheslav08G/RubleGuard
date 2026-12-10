"""Deterministic clarification of a bounded ordinary purchase.
Only fully recognized turns enter this path; no unknown condition is discarded.
Money remains integer kopecks, and payout terms require explicit confirmation.
"""
import re
from decimal import Decimal
from technical.engine import valid_terms

ONES=dict(zip('один два три четыре пять шесть семь восемь девять'.split(),range(1,10)))
ONES.update(одна=1,одно=1,две=2)
TEENS=dict(zip('десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать'.split(),range(10,20)))
TENS=dict(zip('двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто'.split(),range(20,100,10)))
HUNDREDS=dict(zip('сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот'.split(),range(100,1000,100)))
SCALES={'миллион':1000000,'миллиона':1000000,'миллионов':1000000,'тысяча':1000,'тысячу':1000,'тысячи':1000,'тысяч':1000}
WORDS=set(ONES)|set(TEENS)|set(TENS)|set(HUNDREDS)|set(SCALES)|{'ноль'}

def small(tokens):
    if not tokens:return None
    if len(tokens)==1 and tokens[0].isascii() and tokens[0].isdigit() and len(tokens[0])<=3:
        return int(tokens[0])
    tokens=list(tokens);n=0
    if tokens and tokens[0] in HUNDREDS:n+=HUNDREDS[tokens.pop(0)]
    if tokens and tokens[0] in TEENS:n+=TEENS[tokens.pop(0)]
    else:
        if tokens and tokens[0] in TENS:n+=TENS[tokens.pop(0)]
        if tokens and tokens[0] in ONES:n+=ONES[tokens.pop(0)]
    return n if not tokens and n else None

def integer(text):
    text=' '.join(text.split())
    if re.fullmatch(r'(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]{1,12})',text):
        return int(text.replace(' ',''))
    if text=='ноль':return 0
    n=0;group=[];last=1000000000
    for token in text.split():
        if token in SCALES:
            scale=SCALES[token]
            part=small(group) if group else 1
            if part is None or part==0 or scale>=last:return None
            n+=part*scale;group=[];last=scale
        else:group.append(token)
    part=small(group) if group else 0
    return n+part if part is not None and n+part>0 else None

def amount(text):
    text=' '.join(text.split())
    if text in {'косарь','косарик'}:return 100000
    if re.fullmatch(r'(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]{1,12})(?:[.,][0-9]{1,2})?',text):
        value=int(Decimal(text.replace(' ','').replace(',','.'))*100)
    else:
        value=integer(text)
        if value is None:return None
        value*=100
    return value if 1<=value<=100_000_000_000_000 else None

ITEM=r'(?:ноутбук|телефон|смартфон|айфон|iphone|компьютер|планшет|велосипед|технику|вещь|товар|заказ|оборудование)'
GENITIVE=r'(?:ноутбука|телефона|смартфона|айфона|iphone|компьютера|планшета|велосипеда|техники|вещи|товара|оборудования)'
UNIT=r'(?:рублей|рубля|рубль|руб\.?|₽)'
VENUE=r'(?: (?:с рук|на авито|на юле|у продавца|у незнакомца|с доставкой(?: сдэк)?|доставка сдэк))*'
START=re.compile(r'(?:а )?(?:(?:подготовь|оформи|создай|сделай|помоги оформить) (?:мне )?(?:безопасную |безопасном )?покупку '+GENITIVE+r'|(?:покупаю|(?:хочу )?купить) (?:б/у )?'+ITEM+r'|(?:безопасная )?покупка (?:б/у )?'+GENITIVE+r')'+VENUE+r' (?:за|на) (?P<amount>.+?) *'+UNIT+VENUE)
CHANGE=re.compile(r'(?:(?:нет|точнее|исправь сумму|новая сумма|сумма|цена|стоимость|про на|на|за)[:,]? )?(?P<amount>.+?) *'+UNIT+r'(?: за '+ITEM+r')?')
DEADLINE=re.compile(r'(?:(?:срок(?: возврата)?|возврат через|через|за)[: ]+)?(?P<days>.+?) (?:день|дня|дней|суток)')
ACK={'да указана точная сумма покупки ноутбука','на указана точная сумма покупки ноутбука','да сумма указана','сумма указана','да указана'}
YES={'да','подтверждаю','да подтверждаю','согласен','согласна','да согласен','да согласна','все верно','да все верно'}
NO={'нет','не согласен','не согласна'}

def normalize(text):
    return ' '.join(text.casefold().replace('ё','е').split()).strip(' .!?')

def money(value):
    return f'{value//100:,}'.replace(',',' ')+(f',{value%100:02d}' if value%100 else '')+' ₽'

def confirmation(draft):
    return (f"Предлагаю: {money(draft['amount'])} в резерве; продавец получает оплату только после "
            f"подтверждения получения товара покупателем до истечения {draft['deadline']} дн.; "
            "если подтверждения нет в срок, деньги возвращаются покупателю. Подтверждаете эти условия? Ответьте «Да» или укажите изменение.")

def step(history,message):
    """Replay only the recognized purchase path, including pre-upgrade transcripts."""
    if not history:
        turns=[{'user':message,'questions':[]}]
    else:
        turns=[*history,{'user':message,'questions':[]}]
    first=normalize(turns[0]['user'])
    match=START.fullmatch(first)
    initial_days=None
    if not match:
        combined=re.fullmatch(r'(.+?)(?:[,.;] ?| )(?:срок(?: возврата)?(?: составляет)?|возврат через|на срок|через)[: ]+(.+?) (?:день|дня|дней|суток)',first)
        if combined:
            match=START.fullmatch(combined[1]);initial_days=integer(combined[2])
            if initial_days is None or not 1<=initial_days<=365:return None
    if not match:return None
    value=amount(match['amount'])
    if value is None:return None
    draft={'kind':'delivery','amount':value}
    if initial_days is not None:draft['deadline']=initial_days
    changed=False;confirmed=False
    for i,turn in enumerate(turns[1:],1):
        text=normalize(turn['user']);changed=False
        if text in ACK:continue
        if text in YES:
            # No inference from "yes" to an older or unrelated question.
            if 'deadline' not in draft or confirmation(draft) not in turns[i-1].get('questions',[]):
                continue
            if i!=len(turns)-1:return None
            confirmed=True;continue
        if text in NO:
            if i!=len(turns)-1:continue
            return draft,None,['Какие условия покупки нужно изменить? Укажите новую сумму в рублях или срок в днях.']
        match=DEADLINE.fullmatch(text)
        if match:
            value=integer(match['days'])
            if value is None:return None
            if not 1<=value<=365:
                if i!=len(turns)-1:continue
                return draft,None,['Срок возврата должен быть от 1 до 365 дней.']
            draft['deadline']=value;continue
        match=CHANGE.fullmatch(text)
        if match:
            value=amount(match['amount'])
            if value is None:return None
            changed=value!=draft['amount'];draft['amount']=value;continue
        return None
    if confirmed and valid_terms(draft):
        return draft,dict(draft),[]
    prefix=('Обновил сумму: ' if changed else 'Сумму понял: ')+money(draft['amount'])+'.'
    if 'deadline' not in draft:
        return draft,None,[prefix+' На сколько дней зарезервировать деньги до возврата, если ноутбук или другой товар не получен? Например, 14 дней.']
    return draft,None,[confirmation(draft)]

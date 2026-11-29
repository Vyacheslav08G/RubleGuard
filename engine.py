"""Finite-state DSL interpreter. All amounts are integer kopecks."""
from collections import deque

CLASSES = {
 'delivery': ('delivery_confirmed','buyer'),
 'service': ('service_accepted','buyer'),
 'milestone': ('milestone_accepted','buyer'),
 'deposit': ('asset_returned','buyer'),
 'conditional': ('condition_confirmed','oracle'),
}

def compose(kind, amount, deadline, trap=None):
    if not valid_terms({'kind':kind,'amount':amount,'deadline':deadline}) or trap not in (None,'','deadlock','unauthorized','double'):
        raise ValueError('Некорректный тип, сумма или срок')
    event, actor = CLASSES[kind]
    rules = [dict(source='locked',event=event,actor=actor,window='before',target='paid',recipient='seller'),dict(source='locked',event='timeout',actor='clock',window='after',target='refunded',recipient='buyer')]
    if trap == 'deadlock': rules.pop()
    if trap == 'unauthorized': rules[0]['actor']='seller'
    if trap == 'double': rules.append(dict(rules[0],source='paid'))
    return dict(version=1,kind=kind,amount=amount,deadline=deadline,initial='locked',rules=rules)

FIELDS = {'version','kind','amount','deadline','initial','rules'}
RULE_FIELDS = {'source','event','actor','window','target','recipient'}

def valid_terms(c):
    return (isinstance(c,dict) and type(c.get('kind')) is str and c['kind'] in CLASSES
            and type(c.get('amount')) is int and 1<=c['amount']<=100_000_000_000_000
            and type(c.get('deadline')) is int and 1<=c['deadline']<=365)

def schema_ok(c):
    return (valid_terms(c) and set(c)==FIELDS and type(c['version']) is int and c['version']==1
            and c['initial']=='locked' and isinstance(c['rules'],list) and len(c['rules'])<=30
            and all(isinstance(r,dict) and set(r)==RULE_FIELDS and all(type(v) is str and len(v)<=80 for v in r.values()) for r in c['rules']))

def verify(c):
    labels={'schema_and_authority':'Недопустимое событие, полномочия, срок или получатель',
            'conservation':'Не гарантировано сохранение средств',
            'timeout_exit':'Деньги могут зависнуть: нет корректного возврата после срока',
            'terminal_finality':'Повторное списание или переход из конечного состояния',
            'determinism':'Недетерминированные переходы','release_path':'Нет корректного пути исполнения'}
    if not schema_ok(c): return {'ok':False,'errors':['Невалидная схема DSL'],'properties':dict.fromkeys(labels,False)}
    event,actor=CLASSES[c['kind']]
    release=('locked',event,actor,'before','paid','seller')
    refund=('locked','timeout','clock','after','refunded','buyer')
    rows=[tuple(r[k] for k in ('source','event','actor','window','target','recipient')) for r in c['rules']]
    selectors=[r[:4] for r in rows]; unique=len(set(selectors))==len(selectors)
    props={'schema_and_authority':all(r in (release,refund) for r in rows),
           'conservation':unique and all(r[0]=='locked' and (r[4],r[5]) in (('paid','seller'),('refunded','buyer')) for r in rows),
           'timeout_exit':refund in rows and selectors.count(refund[:4])==1,
           'terminal_finality':all(r[0]=='locked' for r in rows), 'determinism':unique,
           'release_path':release in rows and selectors.count(release[:4])==1}
    return {'ok':all(props.values()),'errors':[labels[k] for k,v in props.items() if not v],'properties':props}

def critique(c):
    v=verify(c)
    return {'verdict':v,'attacks':v['errors'] or ['Попытка повторного платежа отклоняется','Подмена роли отклоняется','Истечение срока ведёт к возврату']}

def execute(c,state,event,actor,day):
    if not verify(c)['ok']: raise ValueError('Контракт не прошёл верификацию')
    if type(day) is not int or day<0: raise ValueError('Некорректный день')
    if state not in ('locked','paid','refunded') or type(event) is not str or type(actor) is not str: raise ValueError('Некорректное состояние')
    window='before' if day<c['deadline'] else 'after'
    for r in c['rules']:
        if (r['source'],r['event'],r['actor'],r['window'])==(state,event,actor,window): return r['target']
    return state

def balances(c,state):
    if state not in ('locked','paid','refunded') or not valid_terms(c): raise ValueError('Invalid balance input')
    return {'escrow':c['amount'] if state=='locked' else 0,'buyer':c['amount'] if state=='refunded' else 0,'seller':c['amount'] if state=='paid' else 0}

def simulate(c,events):
    """Replay a bounded timeline from locked, never trust caller-provided state."""
    if not verify(c)['ok'] or not isinstance(events,list) or len(events)>1000: raise ValueError('Invalid contract or events')
    state='locked'; last=0; trace=[]
    for e in events:
        if not isinstance(e,dict) or set(e)!={'event','actor','day'} or type(e['day']) is not int or e['day']<last: raise ValueError('Время симуляции не может идти назад')
        previous=state; state=execute(c,state,e['event'],e['actor'],e['day']); last=e['day']
        trace.append(dict(e,**{'from':previous,'to':state,'balances':balances(c,state)}))
    return {'state':state,'balances':balances(c,state),'day':last,'trace':trace}


def benchmark():
    rows=[]
    for kind in CLASSES:
        for i in range(10):
            trap=[None]*7+['deadlock','unauthorized','double']
            c=compose(kind,10000+i*100,3+i,trap[i]); expected=trap[i] is None
            actual=verify(c)['ok']; rows.append(dict(kind=kind,case=i+1,trap=trap[i],expected=expected,actual=actual,correct=actual==expected))
    return {'total':len(rows),'correct':sum(r['correct'] for r in rows),'rows':rows}

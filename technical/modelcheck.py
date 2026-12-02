"""Explore actual DSL transitions, including rejected contracts, over a finite event alphabet."""
from collections import deque
from technical.engine import CLASSES, verify, schema_ok

def explore(c):
    verdict=verify(c)
    try:
        if not schema_ok(c): raise ValueError("Invalid DSL schema")
        rules=c['rules']; deadline=c['deadline']; amount=c['amount']; expected,role=CLASSES[c['kind']]
        assert isinstance(rules,list) and len(rules)<=30 and type(deadline) is int and 1<=deadline<=365 and type(amount) is int and amount>0
        assert all(isinstance(r,dict) and all(isinstance(r.get(k),str) for k in ('source','event','actor','window','target','recipient')) for r in rules)
    except (KeyError,TypeError,AssertionError,ValueError): return {'verdict':verdict,'states':0,'edges':0,'counterexamples':{'schema':[]}}
    alphabet=sorted({(expected,role),(expected,'seller'),('timeout','clock')} | {(r['event'],r['actor']) for r in rules})
    start=('locked',0,0,'before'); queue=deque([(start,[])]); seen={start}; edges=0; failures={}
    while queue:
        (state,buyer,seller,window),trace=queue.popleft()
        if state=='locked' and window=='after' and not any(r['source']==state and r['event']=='timeout' and r['actor']=='clock' and r['window']=='after' and r['target']=='refunded' and r['recipient']=='buyer' for r in rules): failures.setdefault('Нет гарантированного возврата',trace)
        for w in (['before','after'] if window=='before' else ['after']):
            for event,actor in alphabet:
                matches=[r for r in rules if (r['source'],r['event'],r['actor'],r['window'])==(state,event,actor,w)]
                if len(matches)>1: failures.setdefault('Неоднозначный переход',trace+[{'event':event,'actor':actor,'window':w}])
                for r in matches or [None]:
                    target=r['target'] if r else state; b=buyer+int(bool(r and r['recipient']=='buyer')); s=seller+int(bool(r and r['recipient']=='seller'))
                    step={'from':state,'to':target,'event':event,'actor':actor,'window':w,'buyer_kopecks':b*amount,'seller_kopecks':s*amount}; path=trace+[step];edges+=1
                    if target not in ('locked','paid','refunded') or (target=='locked' and b+s!=0) or (target=='paid' and (b,s)!=(0,1)) or (target=='refunded' and (b,s)!=(1,0)):
                        failures.setdefault('Нарушение баланса или состояния',path)
                    if b+s>1: failures.setdefault('Повторная выплата',path);continue
                    if r and state!='locked': failures.setdefault('Переход из финала',path)
                    if r and (event,actor,w,target,r['recipient']) not in [(expected,role,'before','paid','seller'),('timeout','clock','after','refunded','buyer')]: failures.setdefault('Нарушение полномочий или условий',path)
                    nxt=(target,b,s,w)
                    if nxt not in seen:seen.add(nxt);queue.append((nxt,path))
    if not any(s[0]=='paid' and s[1:3]==(0,1) for s in seen): failures.setdefault('Нет достижимого корректного исполнения',[])
    if not any(s[0]=='refunded' and s[1:3]==(1,0) for s in seen): failures.setdefault('Нет достижимого корректного возврата',[])
    return {'verdict':verdict,'states':len(seen),'edges':edges,'counterexamples':failures,'scope':'Два временных интервала, все события и роли из DSL, остановка после повторной выплаты. Не доказательство для произвольных контрактов.'}

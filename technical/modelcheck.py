"""Explore actual DSL transitions, including rejected contracts, over a finite event alphabet."""
from collections import deque
from technical.engine import CLASSES, verify, schema_ok, dependency_checks, transition_enabled

def explore(c):
    if isinstance(c, dict) and c.get('version') == 2:
        from technical.dsl_v2 import explore_v2
        return explore_v2(c)
    verdict=verify(c)
    try:
        if not schema_ok(c): raise ValueError("Invalid DSL schema")
        rules=c['rules']; deadline=c['deadline']; amount=c['amount']; expected,role=CLASSES[c['kind']]
        assert isinstance(rules,list) and len(rules)<=30 and type(deadline) is int and 1<=deadline<=365 and type(amount) is int and amount>0
        assert all(isinstance(r,dict) and all(isinstance(r.get(k),str) for k in ('source','event','actor','window','target','recipient')) for r in rules)
    except (KeyError,TypeError,AssertionError,ValueError): return {'verdict':verdict,'states':0,'edges':0,'counterexamples':{'schema':[]}}
    alphabet=sorted({(expected,role),(expected,'seller'),('timeout','clock'),('dispute_opened','buyer'),
                     ('dispute_refund','arbiter'),('dispute_release','arbiter'),('dispute_refund','buyer'),('dispute_refund','seller')}
                    | {(r['event'],r['actor']) for r in rules})
    start=('locked',0,0,'before'); queue=deque([(start,[])]); seen={start}; edges=0; failures={}
    if not dependency_checks(c)[0]:
        failures['Круговая зависимость'] = [{'requires': c['requires']}]
    dispute_refunded = False
    dispute_released = False
    normal_release_reached = False
    while queue:
        (state,buyer,seller,window),trace=queue.popleft()
        if state=='locked' and window=='after' and not any(r['source']==state and r['event']=='timeout' and r['actor']=='clock' and r['window']=='after' and r['target']=='refunded' and r['recipient']=='buyer' for r in rules): failures.setdefault('Нет гарантированного возврата',trace)
        for w in (['before','after'] if window=='before' else ['after']):
            for event,actor in alphabet:
                matches=[r for r in rules if (r['source'],r['event'],r['actor'],r['window'])==(state,event,actor,w)]
                if len(matches)>1: failures.setdefault('Неоднозначный переход',trace+[{'event':event,'actor':actor,'window':w}])
                if state == 'locked' and (event,actor,w) == ('dispute_opened','buyer','before'):
                    matches = [dict(target='disputed', recipient='escrow')]
                arbitration = state == 'disputed' and (event,actor,w) in (('dispute_refund','arbiter','before'),('dispute_release','arbiter','before'))
                if arbitration:
                    if event == 'dispute_refund':
                        matches = [dict(target='refunded', recipient='buyer')]
                    else:
                        matches = [dict(target='paid', recipient='seller')]
                elif state == 'disputed':
                    matches = [r for r in rules if (r['source'],r['event'],r['actor'],r['window']) ==
                               ('locked',event,actor,w)] if (event,actor,w) == ('timeout','clock','after') else []
                if state in ('locked', 'disputed') and not arbitration:
                    matches = [r for r in matches if transition_enabled(c, event, r['target'])]
                for r in matches or [None]:
                    target=r['target'] if r else state; b=buyer+int(bool(r and r['recipient']=='buyer')); s=seller+int(bool(r and r['recipient']=='seller'))
                    step={'from':state,'to':target,'event':event,'actor':actor,'window':w,'buyer_kopecks':b*amount,'seller_kopecks':s*amount}; path=trace+[step];edges+=1
                    if target not in ('locked','disputed','paid','refunded') or (target in ('locked','disputed') and b+s!=0) or (target=='paid' and (b,s)!=(0,1)) or (target=='refunded' and (b,s)!=(1,0)):
                        failures.setdefault('Нарушение баланса или состояния',path)
                    if b+s>1: failures.setdefault('Повторная выплата',path);continue
                    if r and state in ('paid','refunded'): failures.setdefault('Переход из финала',path)
                    if r and (event,actor,w,target,r['recipient']) not in [(expected,role,'before','paid','seller'),('timeout','clock','after','refunded','buyer'),('dispute_opened','buyer','before','disputed','escrow'),('dispute_refund','arbiter','before','refunded','buyer'),('dispute_release','arbiter','before','paid','seller')]: failures.setdefault('Нарушение полномочий или условий',path)
                    if state == 'locked' and (event, actor, w, target, r['recipient'] if r else None) == (expected, role, 'before', 'paid', 'seller'):
                        normal_release_reached = True
                    if state == 'disputed' and event == 'timeout' and target == 'refunded' and (b,s) == (1,0):
                        dispute_refunded = True
                    if state == 'disputed' and event == 'dispute_release' and target == 'paid' and (b,s) == (0,1):
                        dispute_released = True
                    nxt=(target,b,s,w)
                    if nxt not in seen:seen.add(nxt);queue.append((nxt,path))
    if not dispute_refunded:
        failures.setdefault('Возврат после открытия спора недостижим', [])
    if not dispute_released:
        failures.setdefault('Выплата продавцу по решению арбитра недостижима', [])
    if not normal_release_reached or not any(s[0]=='paid' and s[1:3]==(0,1) for s in seen): failures.setdefault('Нет достижимого корректного исполнения',[])
    if not any(s[0]=='refunded' and s[1:3]==(1,0) for s in seen): failures.setdefault('Нет достижимого корректного возврата',[])
    return {'verdict':verdict,'states':len(seen),'edges':edges,'counterexamples':failures,'scope':'Два временных интервала, все события и роли из DSL, остановка после повторной выплаты. Не доказательство для произвольных контрактов.'}

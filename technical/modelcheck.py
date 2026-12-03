"""Explore actual DSL transitions, including rejected contracts, over a finite event alphabet."""
from collections import defaultdict, deque
from technical.engine import CLASSES, verify, schema_ok, dependency_checks, transition_enabled

def predecessors_of(goals, reverse_edges):
    """Nodes with a finite path to any goal in the reachable transition graph."""
    reached = set(goals)
    queue = deque(reached)
    while queue:
        for previous in reverse_edges[queue.popleft()]:
            if previous not in reached:
                reached.add(previous)
                queue.append(previous)
    return reached


def explore(c):
    verdict=verify(c)
    try:
        if not schema_ok(c): raise ValueError("Invalid DSL schema")
        rules=c['rules']; deadline=c['deadline']; amount=c['amount']; expected,role=CLASSES[c['kind']]
        assert isinstance(rules,list) and len(rules)<=30 and type(deadline) is int and 1<=deadline<=365 and type(amount) is int and amount>0
        assert all(isinstance(r,dict) and all(isinstance(r.get(k),str) for k in ('source','event','actor','window','target','recipient')) for r in rules)
    except (KeyError,TypeError,AssertionError,ValueError): return {'verdict':verdict,'states':0,'edges':0,'no_deadlock':None,'counterexamples':{'schema':[]}}
    alphabet=sorted({(expected,role),(expected,'seller'),('timeout','clock'),('dispute_opened','buyer')} | {(r['event'],r['actor']) for r in rules})
    start=('locked',0,0,'before'); queue=deque([start]); paths={start:[]}; edges=0; failures={}
    reverse_edges = defaultdict(set)
    if not dependency_checks(c)[0]:
        failures['Круговая зависимость'] = [{'requires': c['requires']}]
    while queue:
        node = queue.popleft()
        state,buyer,seller,window = node
        trace = paths[node]
        if window == 'before':
            later = (state, buyer, seller, 'after')
            reverse_edges[later].add(node)
            edges += 1
            if later not in paths:
                paths[later] = trace + [{'from':state, 'to':state, 'event':'deadline_reached',
                                         'actor':'clock', 'window':'after', 'buyer_kopecks':buyer*amount,
                                         'seller_kopecks':seller*amount}]
                queue.append(later)
        if state=='locked' and window=='after' and not any(transition_enabled(c, 'timeout', 'refunded') and r['source']==state and r['event']=='timeout' and r['actor']=='clock' and r['window']=='after' and r['target']=='refunded' and r['recipient']=='buyer' for r in rules): failures.setdefault('Нет гарантированного возврата',trace)
        for w in (['before','after'] if window=='before' else ['after']):
            for event,actor in alphabet:
                matches=[r for r in rules if (r['source'],r['event'],r['actor'],r['window'])==(state,event,actor,w)]
                if len(matches)>1: failures.setdefault('Неоднозначный переход',trace+[{'event':event,'actor':actor,'window':w}])
                if state == 'locked' and (event,actor,w) == ('dispute_opened','buyer','before'):
                    matches = [dict(target='disputed', recipient='escrow')]
                if state == 'disputed':
                    matches = [r for r in rules if (r['source'],r['event'],r['actor'],r['window']) ==
                               ('locked',event,actor,w)] if (event,actor,w) == ('timeout','clock','after') else []
                if state in ('locked', 'disputed'):
                    matches = [r for r in matches if transition_enabled(c, event, r['target'])]
                for r in matches or [None]:
                    target=r['target'] if r else state; b=buyer+int(bool(r and r['recipient']=='buyer')); s=seller+int(bool(r and r['recipient']=='seller'))
                    step={'from':state,'to':target,'event':event,'actor':actor,'window':w,'buyer_kopecks':b*amount,'seller_kopecks':s*amount}; path=trace+[step];edges+=1
                    if target not in ('locked','disputed','paid','refunded') or (target in ('locked','disputed') and b+s!=0) or (target=='paid' and (b,s)!=(0,1)) or (target=='refunded' and (b,s)!=(1,0)):
                        failures.setdefault('Нарушение баланса или состояния',path)
                    if b+s>1: failures.setdefault('Повторная выплата',path);continue
                    if r and state in ('paid','refunded'): failures.setdefault('Переход из финала',path)
                    if r and (event,actor,w,target,r['recipient']) not in [(expected,role,'before','paid','seller'),('timeout','clock','after','refunded','buyer'),('dispute_opened','buyer','before','disputed','escrow')]: failures.setdefault('Нарушение полномочий или условий',path)
                    nxt = (target,b,s,w)
                    reverse_edges[nxt].add(node)
                    if nxt not in paths:
                        paths[nxt] = path
                        queue.append(nxt)

    refunded = [n for n in paths if n[:3] == ('refunded',1,0)]
    paid = [n for n in paths if n[:3] == ('paid',0,1)]
    can_refund = predecessors_of(refunded, reverse_edges)
    can_settle = predecessors_of(paid + refunded, reverse_edges)
    stuck = next((n for n in paths if n[1:3] == (0,0) and n not in can_settle), None)
    if stuck is not None:
        failures['Резерв без достижимого расчёта'] = paths[stuck]
    for node in paths:
        if node[0] == 'disputed' and node not in can_refund:
            failures['Возврат после открытия спора недостижим'] = paths[node]
            break
    if not paid: failures.setdefault('Нет достижимого корректного исполнения',[])
    if not refunded: failures.setdefault('Нет достижимого корректного возврата',[])
    return {'verdict':verdict,'states':len(paths),'edges':edges,'no_deadlock':stuck is None,'counterexamples':failures,'scope':'Два временных интервала, все события и роли из DSL, остановка после повторной выплаты. Не доказательство для произвольных контрактов.'}

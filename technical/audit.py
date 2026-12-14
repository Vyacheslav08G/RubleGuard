from technical.engine import verify,compose,execute,balances,CLASSES,valid_terms,schema_ok
import hashlib,json

def audit(c):
    if isinstance(c, dict) and c.get('version') == 2:
        from technical.dsl_v2 import verify_v2, simulate_v2
        v = verify_v2(c)
        checks = [{'name': k, 'ok': ok, 'detail': 'Свойство выполнено в DSL v2' if ok else 'Свойство не подтверждено'} for k, ok in v['properties'].items()]
        traces = []
        if v['ok']:
            happy = [{'type': 'FUND', 'actor': 'buyer', 'amount_kopecks': c['amount']}]
            if c['kind'] == 'escrow_delivery':
                happy.append({'type': 'CONFIRM_DELIVERY', 'actor': 'buyer'})
            elif c['kind'] == 'milestone_service':
                happy.extend({'type': 'APPROVE_TRANCHE', 'actor': 'buyer', 'tranche_index': idx} for idx in range(len(c['tranches'])))
            elif c['kind'] == 'rental_deposit':
                happy.append({'type': 'ASSET_RETURNED_OK', 'actor': 'buyer'})
            elif c['kind'] == 'crowdfund_refund':
                happy.append({'type': 'GOAL_REACHED', 'actor': 'clock'})
            elif c['kind'] == 'conditional_recurring':
                happy.append({'type': 'CONFIRM_STEP', 'actor': 'oracle', 'amount_kopecks': c['per_step_max']})
            r_ok = simulate_v2(c, happy)
            r_to = simulate_v2(c, [{'type': 'FUND', 'actor': 'buyer', 'amount_kopecks': c['amount']}, {'type': 'TIMEOUT_EXPIRED', 'actor': 'clock', 'days_elapsed': c['deadline']}])
            traces = [
                {'name': 'Успешная сделка (v2)', 'steps': r_ok['trace'], 'final': r_ok['state']},
                {'name': 'Просрочка (v2)', 'steps': r_to['trace'], 'final': r_to['state']},
            ]
        return {'verdict': v, 'checks': checks, 'traces': traces, 'fingerprint': hashlib.sha256(json.dumps(c, sort_keys=True, ensure_ascii=False).encode()).hexdigest()}
    v=verify(c); checks=[]
    for name,label in [('schema_and_authority','Схема и полномочия'),('conservation','Сохранение средств'),('timeout_exit','Возврат по сроку'),('terminal_finality','Необратимость финала'), ('dispute_refund_reachable','Возврат при споре'), ('no_circular_wait','Нет кругового ожидания'), ('consistent_outcomes','Совместимость исходов'), ('conditional_payout','Выплата после исполнения')]:
        checks.append({'name':label,'ok':v['properties'][name],'detail':'Свойство выполнено в ограниченной модели' if v['properties'][name] else 'Свойство не подтверждено'})
    traces=[]
    if v['ok']:
        event,actor=CLASSES[c['kind']]; deadline=c['deadline']
        for label,seq in [('Успешная сделка',[(event,actor,0)]),('Просрочка',[('timeout','clock',deadline)]),('Подмена роли',[(event,'seller',0),('timeout','clock',deadline)]),('Повтор выплаты',[(event,actor,0),(event,actor,0)]),('Граница срока',[(event,actor,deadline),('timeout','clock',deadline)]), ('Спор покупателя', [('dispute_opened','buyer',0),(event,actor,0),('timeout','clock',deadline)])]:
            s='locked'; steps=[]
            for e,a,d in seq:
                nxt=execute(c,s,e,a,d); b=balances(c,nxt);steps.append({'event':e,'actor':a,'day':d,'from':s,'to':nxt,'balances':b});s=nxt
            traces.append({'name':label,'steps':steps,'final':s})
    return {'verdict':v,'checks':checks,'traces':traces,'fingerprint':hashlib.sha256(json.dumps(c,sort_keys=True,ensure_ascii=False).encode()).hexdigest()}

def requires_clarification(c):
    if not isinstance(c, dict):
        return False
    props = verify(c)['properties']
    rules = c.get('rules')
    # Never silently overwrite an authentic refundable-deposit rule (asset_returned -> refunded -> buyer).
    refundable_deposit = isinstance(rules, list) and any(
        isinstance(r, dict)
        and r.get('event') == 'asset_returned'
        and r.get('target') == 'refunded'
        and r.get('recipient') == 'buyer'
        for r in rules
    )
    return (('requires' in c and not props['supported_dependencies'])
            or (props['schema_and_authority'] is False and isinstance(rules,list) and
                any(isinstance(r,dict) and r.get('event')=='request_payment' for r in rules))
            or (schema_ok(c) and not props['consistent_outcomes'])
            or refundable_deposit)


def repair(c):
    if not valid_terms(c) or type(c.get('version')) is not int or c['version']!=1 or c.get('initial')!='locked': raise ValueError('Невозможно восстановить условия без уточнения')
    if requires_clarification(c):
        raise ValueError('Условия меняют порядок или исход расчёта. Уточните их у сторон.')
    before=audit(c); fixed=compose(c['kind'],c['amount'],c['deadline']);return {'before':before,'contract':fixed,'after':audit(fixed),'warning':'Восстановлен стандартный шаблон. Сверьте намерение и подтвердите вручную.'}

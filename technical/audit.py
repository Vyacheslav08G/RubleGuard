from technical.engine import verify,compose,execute,balances,CLASSES,valid_terms,schema_ok,ClarificationRequired
import hashlib,json

def audit(c):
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
    if 'requires' in c and not props['supported_dependencies']:
        return True
    if not schema_ok(c):
        return True
    event, _ = CLASSES[c['kind']]
    premature_payout = any(rule['source'] == 'locked' and rule['recipient'] == 'seller'
                           and rule['event'] != event for rule in c['rules'])
    return premature_payout or not props['consistent_outcomes']



def repair(c):
    if not valid_terms(c) or type(c.get('version')) is not int or c['version']!=1 or c.get('initial')!='locked': raise ValueError('Невозможно восстановить условия без уточнения')
    if requires_clarification(c):
        raise ClarificationRequired('Условия меняют порядок или исход расчёта. Уточните их у сторон.')
    before=audit(c); fixed=compose(c['kind'],c['amount'],c['deadline']);return {'before':before,'contract':fixed,'after':audit(fixed),'warning':'Восстановлен стандартный шаблон. Сверьте намерение и подтвердите вручную.'}

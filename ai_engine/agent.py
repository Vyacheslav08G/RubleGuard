"""Bounded agent: plan, compose, inspect, repair, verify, simulate, report."""
import json
from ai_engine import ai
from ai_engine.consensus import IncompleteReview, QUESTIONS as CONSENSUS_QUESTIONS
from ai_engine.deal_risks import assess_risk, QUESTIONS
from technical.engine import compose, verify
from technical.audit import audit, repair, requires_clarification
from technical.modelcheck import explore


def run(d):
    steps=[]
    def step(name,status,detail): steps.append(dict(name=name,status=status,detail=detail))
    source=d.get('source','manual'); intent=str(d.get('intent',''))[:4000]
    from technical import pii
    intent, _ = pii.sanitize_text(intent)
    effective_mode = 'gigachat' if source == 'ai' else 'deterministic'
    risk = assess_risk(intent)
    if risk:
        result={'status':'needs_input','mode':'deterministic','questions':[QUESTIONS[risk]],'steps':steps}
        if source=='ai':result['consensus']=ai.generate(intent)['consensus']
        return result
    proposal = {}
    if source=='ai':
        if not ai.configured(): return {'status':'needs_input','mode':'offline','questions':['Подключите GigaChat или выберите ручные параметры.'],'steps':steps}
        try:
            proposal=ai.generate(intent)
        except IncompleteReview as exc:
            return {'status':'needs_input','mode':'offline','provider_unavailable':True,'questions':[CONSENSUS_QUESTIONS.get(exc.reason) or 'Проверка условий прервалась. Уточните условия сделки вручную.'],'steps':steps}
        except (OSError, TimeoutError):
            from ai_engine.local_interview import interpret
            _, parsed_terms, qs = interpret(intent, None)
            if not parsed_terms:
                return {'status':'needs_input','mode':'offline','provider_unavailable':True,'questions':qs,'steps':steps}
            c=compose(**parsed_terms); effective_mode='offline'
            step('Интервьюер','warning','GigaChat недоступен; условия извлечены локальным парсером.')
        else:
            if 'questions' in proposal: return {'status':'needs_input','mode':'gigachat','questions':proposal['questions'],'steps':steps,'consensus':proposal.get('consensus')}
            c=proposal['proposal'];step('Интервьюер','ok','Параметры предложены GigaChat; требуется сверка человеком.')
            if proposal.get('consensus'):step('Независимая смысловая проверка','ok','Согласование параметров и проверка DSL; подтверждение пользователя обязательно.')
    elif source=='manual':
        c=compose(d['kind'],d['amount'],d['deadline'],d.get('trap'));step('Интервьюер','ok','Явные параметры пользователя.')
    else: raise ValueError('Unknown source')
    if c['amount']>100_000_000_000_000: raise ValueError('Amount too large')
    step('Композер','ok','Создан DSL v1.')
    initial=c; before=verify(c); first=explore(c)
    step('Верификатор','ok' if before['ok'] else 'warning','Допущен' if before['ok'] else '; '.join(before['errors']))
    step('Критик','ok' if not first['counterexamples'] else 'warning',f"Состояний: {first['states']}; контрпримеров: {len(first['counterexamples'])}.")
    if not before['ok'] and requires_clarification(c):
        return {'status':'needs_input','mode':effective_mode,'questions':before['errors'],'steps':steps,'candidate':None}
    if not before['ok']:
        c=repair(c)['contract'];step('Исправление','ok','Восстановлены правила стандартного шаблона без изменения суммы, срока и типа.')
    after=verify(c); final=explore(c)
    unchanged=all(c[k]==initial[k] for k in ('kind','amount','deadline','version','initial'))
    ok=after['ok'] and unchanged and not final['counterexamples']
    step('Повторная проверка','ok' if ok else 'error','Допуск только после независимой проверки.' if ok else 'Исполнение заблокировано.')
    report=audit(c) if ok else None
    if ok: step('Симулятор','ok',f"Проверено {len(report['traces'])} сценариев, включая просрочку и подмену роли.")
    result={'status':'ready' if ok else 'blocked','mode':effective_mode,'steps':steps,'initial':initial,'candidate':c if ok else None,'before':before,'after':after,'initial_graph':first,'final_graph':final,'audit':report,'requires_review':True}
    if effective_mode == 'offline' and source == 'ai':
        result['provider_unavailable'] = True
    if source=='ai' and proposal.get('consensus'):result['consensus']=proposal['consensus']
    if d.get('recommend') is True:
        if ai.configured():
            try:
                result['recommendation']=ai.chat('Объясни результаты агента и риски. Предложи, что уточнить до применения. Не меняй условия, не заявляй реальных платежей. '+json.dumps({'before':before,'after':after,'graph':first,'traces':report['traces'] if report else []},ensure_ascii=False),c,system='Ты аналитик учебной модели DSL. Только рекомендации по предоставленным результатам. Не исполняй платежи.')
            except (OSError,ValueError,KeyError,TypeError):result['recommendation']={'mode':'error','answer':'GigaChat недоступен. Детерминированный отчёт сохранён.'}
        else:result['recommendation']={'mode':'offline','answer':'Локальная рекомендация: сверьте сумму, событие и срок; проверьте контрпримеры. GigaChat не подключён.'}
    return result

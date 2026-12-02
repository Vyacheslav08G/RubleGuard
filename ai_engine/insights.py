"""Compare two sandbox scenarios using the real deterministic engine."""
from technical.engine import compose, verify, execute, CLASSES, balances
from ai_engine.ai import configured, chat
import json


def compare_scenarios(data):
    amount = data['amount']
    lang = data.get('language', 'ru')
    variants = []
    for key in ('a', 'b'):
        spec = data[key]
        c = compose(spec['kind'], amount, spec['deadline'], spec.get('trap'))
        verdict = verify(c)
        event, actor = CLASSES[c['kind']]
        outcomes = {}
        if verdict['ok']:
            for label, ev, who, day in [('success',event,actor,c['deadline']-1),('timeout','timeout','clock',c['deadline']),('wrong_actor',event,'seller',0)]:
                state = execute(c,'locked',ev,who,day)
                outcomes[label] = {'state':state,'balances':balances(c,state)}
        variants.append({'kind':c['kind'],'deadline':c['deadline'],'amount':amount,'actor':actor,'event':event,'verified':verdict['ok'],'errors':verdict['errors'],'outcomes':outcomes})
    a,b = variants
    if a['verified'] != b['verified']:
        code = 'a_only' if a['verified'] else 'b_only'
    elif not a['verified']:
        code = 'neither'
    elif a['actor'] != b['actor']:
        code = 'authority'
    elif a['deadline'] != b['deadline']:
        code = 'deadline'
    else:
        code = 'equivalent'
    result = {'variants':variants,'recommendation':code,'mode':'deterministic'}
    if data.get('ai') is True:
        if not configured():
            result['ai']={'mode':'offline','answer': 'API key is not configured. Use the deterministic comparison.' if lang=='en' else 'API-ключ не настроен. Используйте детерминированное сравнение.'}
        else:
            system = ('Answer in English.' if lang=='en' else 'Отвечай по-русски.') + ' You are a sandbox contract analyst. Compare only the supplied measured results. Explain trade-offs in deadlines and confirmation authority. Never recommend a rejected contract for execution. Do not invent probabilities, financial savings, or regulatory approval. Never execute or modify a contract.'
            try:
                result['ai']=chat(json.dumps(result,ensure_ascii=False),system=system)
            except (OSError, ValueError, KeyError, TypeError):
                result['ai']={'mode':'error','answer':'Could not obtain GigaChat advice. The deterministic comparison is available.' if lang=='en' else 'Не удалось получить рекомендацию GigaChat. Детерминированное сравнение доступно.'}
    return result

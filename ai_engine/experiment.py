from ai_engine.ai import chat,configured
from ai_engine.deal_risks import require_compatible_intent
from technical.engine import verify
from technical.audit import requires_clarification
import json, math

def parse(raw):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d: raise ValueError('Duplicate JSON key')
            d[k]=v
        return d
    def constant(value): raise ValueError('Non-finite JSON number')
    if not isinstance(raw,str): raise ValueError('Expected JSON text')
    result=json.loads(raw.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip(),object_pairs_hook=pairs,parse_constant=constant)
    def check(value,depth=0):
        if depth>40:raise ValueError("JSON too deep")
        if isinstance(value,float) and not math.isfinite(value):raise ValueError("Non-finite JSON number")
        if isinstance(value,dict):
            for v in value.values():check(v,depth+1)
        elif isinstance(value,list):
            for v in value:check(v,depth+1)
    check(result)
    if not isinstance(result,dict): raise ValueError('Expected JSON object')
    return result

def compare(contract, intent=''):
    require_compatible_intent(intent)
    if not isinstance(contract,dict):
        raise ValueError('Ожидается объект DSL.')
    if requires_clarification(contract):
        return {'mode':'deterministic','measured':False,'accepted':False,'candidate':None,
                'before':verify(contract),'questions':['Какие условия стороны согласовали для выплаты и возврата?'],
                'message':'Уточните спорные условия у сторон перед изменением контракта.'}
    if not configured(): return {'mode':'offline','measured':False,'message':'Подключите GigaChat для независимой критики. Локальный аудит доступен в центре безопасности.'}
    before=verify(contract)
    critic=chat('Найди нарушения правил и предложи исправления, не меняя сумму, тип и срок.',contract,system='Ты независимый критик DSL. Допустимы только переходы locked -> paid при подтверждении уполномоченной ролью до срока и locked -> refunded по timeout от clock после срока. Запрещены повторные выплаты. Объясни проблемы.')
    unavailable = {'mode':'offline','measured':False,'accepted':False,'candidate':None,
                   'message':'Эксперимент требует двух ответов GigaChat.'}
    if critic.get('mode') != 'gigachat' or not isinstance(critic.get('answer'),str):
        return unavailable
    repair=chat('Исправь только rules, верни исключительно полный JSON контракта. Замечания критика: '+critic['answer'],contract,system='Ты агент исправления DSL. Сохраняй version, initial, kind, amount, deadline. Не меняй намерение сделки. Верни JSON.')
    if repair.get('mode') != 'gigachat' or not isinstance(repair.get('answer'),str):
        return unavailable
    try: candidate=parse(repair['answer']); unchanged=all(candidate.get(k)==contract.get(k) for k in ('version','initial','kind','amount','deadline')); after=verify(candidate)
    except (ValueError,AttributeError,TypeError): return {'mode':'gigachat','measured':True,'before':before,'critique':critic['answer'],'accepted':False,'message':'Ответ агента не является корректным JSON.'}
    return {'mode':'gigachat','measured':True,'before':before,'after':after,'critique':critic['answer'],'accepted':unchanged and after['ok'],'candidate':candidate if unchanged and after['ok'] else None,'message':'Один эксперимент над черновиком; не метрика прироста на 50 сделках.'}

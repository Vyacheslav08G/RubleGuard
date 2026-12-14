from ai_engine.ai import chat,configured
from technical.engine import verify
import json, math

def _extract_balanced_object(text):
    start = text.find('{')
    if start < 0:
        return None
    depth = 0
    in_string = False
    escape = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_string:
            if escape:
                escape = False
            elif ch == '\\':
                escape = True
            elif ch == '"':
                in_string = False
        else:
            if ch == '"':
                in_string = True
            elif ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    return text[start:idx + 1]
    return None


def parse(raw):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d: raise ValueError('Duplicate JSON key')
            d[k]=v
        return d
    def constant(value): raise ValueError('Non-finite JSON number')
    if not isinstance(raw,str): raise ValueError('Expected JSON text')
    cleaned=raw.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip()
    try:
        result=json.loads(cleaned,object_pairs_hook=pairs,parse_constant=constant)
    except json.JSONDecodeError:
        extracted = _extract_balanced_object(cleaned)
        if extracted is None:
            raise
        result=json.loads(extracted,object_pairs_hook=pairs,parse_constant=constant)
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

def compare(contract):
    if not configured(): return {'mode':'offline','measured':False,'message':'Подключите GigaChat для независимой критики. Локальный аудит доступен в центре безопасности.'}
    before=verify(contract)
    critic=chat('Найди нарушения правил и предложи исправления, не меняя сумму, тип и срок.',contract,system='Ты независимый критик DSL. Допустимы только переходы locked -> paid при подтверждении уполномоченной ролью до срока и locked -> refunded по timeout от clock после срока. Запрещены повторные выплаты. Объясни проблемы.')
    repair=chat('Исправь только rules, верни исключительно полный JSON контракта. Замечания критика: '+critic['answer'],contract,system='Ты агент исправления DSL. Сохраняй version, initial, kind, amount, deadline. Не меняй намерение сделки. Верни JSON.')
    try: candidate=parse(repair['answer']); unchanged=all(candidate.get(k)==contract.get(k) for k in ('version','initial','kind','amount','deadline')); after=verify(candidate)
    except (ValueError,AttributeError,TypeError): return {'mode':'gigachat','measured':True,'before':before,'critique':critic['answer'],'accepted':False,'message':'Ответ агента не является корректным JSON.'}
    return {'mode':'gigachat','measured':True,'before':before,'after':after,'critique':critic['answer'],'accepted':unchanged and after['ok'],'candidate':candidate if unchanged and after['ok'] else None,'message':'Один эксперимент над черновиком; не метрика прироста на 50 сделках.'}

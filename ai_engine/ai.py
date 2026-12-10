import os,json,ssl,urllib.request,urllib.parse,urllib.error,uuid,time,threading,logging
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
from technical.engine import verify,compose
_lock=threading.Lock(); _token=''; _until=0
_usage_role = ContextVar('gigachat_usage_role', default='assistant')
_usage_entries = ContextVar('gigachat_usage_entries', default=None)
_logger = logging.getLogger(__name__)


@contextmanager
def collect_usage():
    entries = []
    previous = _usage_entries.get()
    token = _usage_entries.set(entries)
    try:
        yield entries
    finally:
        _usage_entries.reset(token)
        if previous is not None:
            previous.extend(entries)


def for_role(role, call, *args, **kwargs):
    token = _usage_role.set(role)
    try:
        return call(*args, **kwargs)
    finally:
        _usage_role.reset(token)


def _tariff(name):
    try:
        value = Decimal(os.getenv(name, ''))
        if value.is_finite() and 0 <= value <= 1_000_000:
            return value
    except InvalidOperation:
        pass
    return None


def _record_usage(payload, response):
    usage = response.get('usage') if isinstance(response, dict) else None
    prompt = usage.get('prompt_tokens') if isinstance(usage, dict) else None
    output = usage.get('completion_tokens') if isinstance(usage, dict) else None
    measured = all(type(n) is int and 0 <= n <= 100_000_000 for n in (prompt, output))
    cost = None
    if measured:
        input_rate = _tariff('RG_GIGACHAT_INPUT_RUB_PER_1K')
        output_rate = _tariff('RG_GIGACHAT_OUTPUT_RUB_PER_1K')
        if input_rate is not None and output_rate is not None:
            cost = str((prompt * input_rate + output * output_rate) / 1000)
    entry = {'role': _usage_role.get(), 'model': payload.get('model'),
             'prompt_tokens': prompt if measured else None,
             'completion_tokens': output if measured else None, 'cost_rub': cost}
    entries = _usage_entries.get()
    if entries is not None:
        entries.append(entry)
    _logger.info('gigachat_usage %s', json.dumps(entry, ensure_ascii=False))


def usage_summary(entries):
    def totals(records):
        priced = all(r['cost_rub'] is not None for r in records)
        return {'calls': len(records), 'measured_calls': sum(r['prompt_tokens'] is not None for r in records),
                'prompt_tokens': sum(r['prompt_tokens'] or 0 for r in records),
                'completion_tokens': sum(r['completion_tokens'] or 0 for r in records),
                'cost_rub': format(sum(Decimal(r['cost_rub']) for r in records), '.6f') if priced else None}

    by_role = {}
    for entry in entries:
        by_role.setdefault(entry['role'], []).append(entry)
    return {**totals(entries), 'by_role': {role: totals(records) for role, records in by_role.items()}}

def configured(): return bool(os.getenv('GIGACHAT_CREDENTIALS') or os.getenv('GIGACHAT_ACCESS_TOKEN'))
def request(url, data, headers):
    headers={'User-Agent':'RubleGuard/19.0',**headers}
    ctx=ssl.create_default_context()
    if os.getenv('GIGACHAT_CA_FILE'): ctx.load_verify_locations(cafile=os.environ['GIGACHAT_CA_FILE'])
    with urllib.request.urlopen(urllib.request.Request(url,data=data,headers=headers),context=ctx,timeout=35) as r: return json.load(r)
def token():
    global _token,_until
    if os.getenv('GIGACHAT_ACCESS_TOKEN'): return os.environ['GIGACHAT_ACCESS_TOKEN']
    with _lock:
        if time.time()<_until:return _token
        key=os.environ['GIGACHAT_CREDENTIALS'].strip().removeprefix('Basic ').strip()
        r=request('https://ngw.devices.sberbank.ru:9443/api/v2/oauth',urllib.parse.urlencode({'scope':os.getenv('GIGACHAT_SCOPE','GIGACHAT_API_PERS')}).encode(),{'Authorization':'Basic '+key,'RqUID':str(uuid.uuid4()),'Content-Type':'application/x-www-form-urlencoded','Accept':'application/json'})
        _token=r['access_token'];_until=time.time()+1500;return _token

def completion(payload):
    """Refresh an expired cached OAuth token once; never silently use offline mode."""
    global _until
    raw=json.dumps(payload,ensure_ascii=False).encode()
    def send(value):
        return request('https://api.giga.chat/v1/chat/completions',raw,{'Authorization':'Bearer '+value,'Content-Type':'application/json','Accept':'application/json'})
    response = None
    try:
        current=token()
        try:
            response = send(current)
        except urllib.error.HTTPError as exc:
            if exc.code!=401 or os.getenv('GIGACHAT_ACCESS_TOKEN'):raise
            with _lock:
                if _token==current:_until=0
            response = send(token())
        return response
    finally:
        _record_usage(payload, response)

def chat(prompt,context=None,system=None,history=None,structured=False):
    if not configured():
        v=verify(context) if isinstance(context,dict) else None
        if system and system.startswith('You advise'):
            answer=('Contract passed verification.' if v and v['ok'] else 'Contract did not pass verification. Review the verifier results.' if v else 'Specify the amount, deadline, confirmation event and responsible party.')
            return {'mode':'offline','answer':answer+' Local mode, not a language model response.'}
        return {'mode':'offline','answer':('Проверка: '+ ('контракт допустим.' if v['ok'] else '; '.join(v['errors'])) if v else 'Уточните сумму, срок, событие подтверждения и ответственного. Для настоящего диалога подключите GigaChat на сервере.')+' Локальный режим, не ответ языковой модели.'}
    prior=[]
    if isinstance(history,list):
        for item in history[-8:]:
            if isinstance(item,dict) and item.get('role') in ('user','assistant') and isinstance(item.get('content'),str):
                prior.append({'role':item['role'],'content':item['content'][:4000]})
    model=os.getenv('GIGACHAT_MODEL','GigaChat-3-Lightning')
    if structured:
        return intent_function(prompt, system, model)
    r=completion({'model':model,'temperature':0.1,'messages':[{'role':'system','content':system or 'Ты консультант по учебным DSL-контрактам. Отвечай по-русски. Не утверждай, что деньги реально переводятся. Не запрашивай секреты. Решение верификатора имеет приоритет.'},*prior,{'role':'user','content':json.dumps({'question':prompt,'contract':context},ensure_ascii=False)}]})
    answer=r['choices'][0]['message']['content']
    if not isinstance(answer,str) or not answer.strip():raise ValueError('Empty GigaChat response')
    return {'mode':'gigachat','answer':answer,'model':model}

def intent_function(prompt, system, model):
    """Two disjoint native decisions. Never execute a function or payment."""
    from ai_engine.experiment import parse
    from ai_engine.consensus import review_terms, clarification, REASONS
    propose = {
        "name":"propose_terms",
        "description":"Сделка полностью определена и поддерживается. Записать согласованные параметры. Не использовать при риске или конфликте.",
        "parameters":{"type":"object","properties":{
            "kind":{"type":"string","enum":["delivery","service","milestone","deposit","conditional"]},
            "amount":{"type":"integer","description":"Полная сумма в копейках, рубли умножить на 100"},
            "deadline":{"type":"integer","description":"Срок возврата в днях от 1 до 365"},
        },"required":["kind","amount","deadline"]},
    }
    clarify = {
        "name":"request_clarification",
        "description":"Записать конкретное существенное возражение или вопрос, если условия отсутствуют, противоречивы или небезопасны.",
        "parameters":{"type":"object","properties":{
            "reason":{"type":"string","enum":sorted(REASONS)},
            "questions":{"type":"array","items":{"type":"string"},"description":"Конкретные вопросы сторонам"},
        },"required":["reason","questions"]},
    }
    payload = {"model":model,"temperature":0.1,"function_call":"auto",
               "functions":[propose,clarify],
               "messages":[{"role":"system","content":system or "Проверь намерение учебной сделки. Выбери ровно одну функцию."},
                           {"role":"user","content":prompt}]}
    response = completion(payload)
    name = args = None
    try:
        call = response["choices"][0]["message"]["function_call"]
        name = call["name"]
        args = call["arguments"]
        args = parse(args if isinstance(args,str) else json.dumps(args,ensure_ascii=False,allow_nan=False))
        if name == "propose_terms" and set(args) == {"kind","amount","deadline"}:
            decision = {"action":"propose",**args}
            if review_terms(decision):
                return {"mode":"gigachat","model":model,"answer":json.dumps(decision,ensure_ascii=False),"format":"function_call"}
        elif name == "request_clarification" and set(args) == {"reason","questions"}:
            decision = {"action":"clarify",**args}
            if clarification(decision):
                return {"mode":"gigachat","model":model,"answer":json.dumps(decision,ensure_ascii=False),"format":"function_call"}
    except (ValueError,TypeError,KeyError,IndexError,RecursionError):
        pass
    # Even when the arguments cannot be parsed, the named objection must survive.
    veto = name == 'request_clarification' or isinstance(args,dict) and bool({'reason','questions'} & args.keys())
    decision = {'action':'clarify','reason':'invalid_objection'} if veto else {}
    return {"mode":"gigachat","model":model,"answer":json.dumps(decision,ensure_ascii=False),"format":"invalid_function_call"}


def generate(intent):
    """Production consensus generation; all results need explicit user review."""
    from ai_engine.consensus import live_cycle
    return live_cycle(intent)

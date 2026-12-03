import os,json,ssl,urllib.request,urllib.parse,urllib.error,uuid,time,threading
from technical.engine import verify,compose
_lock=threading.Lock(); _token=''; _until=0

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
    current=token()
    def send(value):
        return request('https://api.giga.chat/v1/chat/completions',raw,{'Authorization':'Bearer '+value,'Content-Type':'application/json','Accept':'application/json'})
    try:
        return send(current)
    except urllib.error.HTTPError as exc:
        if exc.code!=401 or os.getenv('GIGACHAT_ACCESS_TOKEN'):raise
        with _lock:
            if _token==current:_until=0
        return send(token())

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
    """Native function arguments are untrusted data; no function is executed."""
    from ai_engine.experiment import parse
    name = "record_intent"
    fields = {
        "action": {"type":"string","enum":["propose","clarify"],"description":"propose для полной поддерживаемой сделки, clarify при неполных или несовместимых условиях"},
        "kind": {"type":"string","enum":["delivery","service","milestone","deposit","conditional"],"description":"Тип события выплаты; для propose"},
        "amount": {"type":"integer","description":"Полная сумма в копейках, целое положительное число; для propose"},
        "deadline": {"type":"integer","description":"Срок возврата в днях от 1 до 365; для propose"},
        "reason": {"type":"string","enum":["missing_amount","missing_deadline","missing_kind","circular","contradiction","no_exit","unsafe_payout"],"description":"Причина уточнения; для clarify"},
        "questions": {"type":"array","items":{"type":"string"},"description":"Конкретные вопросы; для clarify"},
    }
    function = {"name":name,"description":"Записать смысловой анализ намерения, не совершая никаких действий с контрактом.",
                "parameters":{"type":"object","properties":fields,"required":["action"]}}
    payload = {"model":model,"temperature":0.1,"function_call":{"name":name},
               "functions":[function],
               "messages":[{"role":"system","content":system or "Проверь намерение учебной сделки."},
                           {"role":"user","content":prompt}]}
    response = completion(payload)
    try:
        call = response["choices"][0]["message"]["function_call"]
        if call["name"] != name:
            raise ValueError("unexpected function")
        args = call["arguments"]
        args = parse(args if isinstance(args,str) else json.dumps(args,ensure_ascii=False,allow_nan=False))
        # Some providers emit empty optional fields. Remove only empty inactive
        # fields, never conflicting values or unknown fields.
        if args.get("action") == "propose":
            if args.get("reason") in (None,""):
                args.pop("reason",None)
            if args.get("questions") in (None,[]):
                args.pop("questions",None)
        elif args.get("action") == "clarify":
            for key in ("kind","amount","deadline"):
                if args.get(key) is None:
                    args.pop(key,None)
        return {"mode":"gigachat","model":model,"answer":json.dumps(args,ensure_ascii=False,allow_nan=False),
                "format":"function_call"}
    except (ValueError,TypeError,KeyError,IndexError,RecursionError):
        return {"mode":"gigachat","model":model,"answer":"{}","format":"invalid_function_call"}


def generate(intent):
    """Production consensus generation; all results need explicit user review."""
    from ai_engine.consensus import live_cycle
    return live_cycle(intent)

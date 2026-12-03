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

def chat(prompt,context=None,system=None,history=None):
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
    r=completion({'model':model,'temperature':0.1,'messages':[{'role':'system','content':system or 'Ты консультант по учебным DSL-контрактам. Отвечай по-русски. Не утверждай, что деньги реально переводятся. Не запрашивай секреты. Решение верификатора имеет приоритет.'},*prior,{'role':'user','content':json.dumps({'question':prompt,'contract':context},ensure_ascii=False)}]})
    answer=r['choices'][0]['message']['content']
    if not isinstance(answer,str) or not answer.strip():raise ValueError('Empty GigaChat response')
    return {'mode':'gigachat','answer':answer,'model':model}

def generate(intent):
    from ai_engine.deal_risks import assess_risk, QUESTIONS
    risk = assess_risk(intent)
    if risk:
        return {'questions':[QUESTIONS[risk]]}
    if not configured(): raise ValueError('Для AI-генерации подключите GigaChat; ручной конструктор доступен без ключа')
    r=chat(intent,system='Извлеки параметры сделки. Верни только JSON с ключами kind (delivery, service, milestone, deposit, conditional), amount (целое число копеек), deadline (целое число дней), questions (массив строк). Если параметр неясен, запиши null и вопрос. Не придумывай условия.')
    from ai_engine.experiment import parse
    d=parse(r['answer'])
    if not isinstance(d,dict): raise ValueError('Модель вернула неверный формат')
    questions=d.get('questions',[])
    if not isinstance(questions,list) or len(questions)>8 or any(not isinstance(q,str) or not q.strip() or len(q)>500 for q in questions): raise ValueError('Некорректные уточнения модели')
    if questions or any(d.get(k) is None for k in ('kind','amount','deadline')): return {'questions':questions or ['Уточните сумму, тип и срок сделки.']}
    return {'proposal':compose(d['kind'],d['amount'],d['deadline'])}

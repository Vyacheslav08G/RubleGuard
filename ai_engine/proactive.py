"""Opt-in durable supervision of saved DSL snapshots. No real payment authority."""
from decimal import Decimal, InvalidOperation
import hashlib,json,secrets
from technical import accounts; from ai_engine import agent_runtime as rt; from ai_engine import ai
from technical.engine import valid_terms
from ai_engine.experiment import parse

PAGE=10
INTERVAL=30
AI_DAILY_BUDGET=5
# Increment only when verification semantics change; do not duplicate audits on cosmetic releases.
AUDIT_SCHEMA=1

def init(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS watch_policies (
        user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        enabled INTEGER NOT NULL, mode TEXT NOT NULL, cursor TEXT NOT NULL DEFAULT '',
        next_scan BIGINT NOT NULL DEFAULT 0, last_scan BIGINT, scanned BIGINT NOT NULL DEFAULT 0);
        CREATE INDEX IF NOT EXISTS watch_due ON watch_policies(enabled,next_scan);
        CREATE TABLE IF NOT EXISTS watch_records (
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        deal_id TEXT NOT NULL, digest TEXT NOT NULL, outcome TEXT NOT NULL,
        task_id TEXT, created BIGINT NOT NULL, PRIMARY KEY(user_id,deal_id,digest));
        CREATE INDEX IF NOT EXISTS watch_history ON watch_records(user_id,created);''')

def settings(uid,enabled,mode='offline'):
    if type(enabled) is not bool or mode not in ('offline','gigachat'):raise accounts.AccountError('Некорректные настройки мониторинга.')
    if enabled and mode=='gigachat' and not ai.configured():raise accounts.AccountError('GigaChat не настроен.',503)
    with accounts.connection() as db:
        accounts.lock(db,'agent_tasks')
        db.execute('''INSERT INTO watch_policies(user_id,enabled,mode,next_scan) VALUES(?,?,?,?)
          ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled,mode=excluded.mode,next_scan=excluded.next_scan,cursor='' ''',(uid,int(enabled),mode,rt.stamp()))
    return status(uid)

def status(uid):
    with accounts.connection() as db:
        r=db.execute('SELECT * FROM watch_policies WHERE user_id=?',(uid,)).fetchone()
        history=[dict(x) for x in db.execute('SELECT deal_id,outcome,task_id,created FROM watch_records WHERE user_id=? ORDER BY created DESC,deal_id LIMIT 20',(uid,))]
    return {'enabled':bool(r and r['enabled']),'mode':r['mode'] if r else 'offline','last_scan':r['last_scan'] if r else None,'scanned':r['scanned'] if r else 0,'history':history,'ai_daily_budget':AI_DAILY_BUDGET}

def _deal_kopecks(deal):
    if type(deal.get('amount_kopecks')) is int:
        return deal['amount_kopecks']
    try:
        dec = Decimal(str(deal['amount'])) * 100
        if dec == dec.to_integral_value():
            return int(dec)
    except (InvalidOperation, KeyError, TypeError, ValueError):
        pass
    return None


def import_draft(uid,d):
    c=d.get('contract');name=d.get('name','Контракт для мониторинга')
    if not valid_terms(c):raise accounts.AccountError('DSL должен содержать допустимые тип, сумму и срок.')
    raw=rt.encode(c)
    if len(raw.encode())>24000:raise accounts.AccountError('DSL слишком большой.')
    return accounts.put_deal(uid,{'id':'watch-'+secrets.token_hex(12),'name':name,'amount_kopecks':c['amount'],'status':'draft','data':{'intent':'Импорт для фонового аудита','kind':c['kind'],'amount':str(Decimal(c['amount'])/100),'deadline':str(c['deadline']),'trap':'','dsl':raw,'dealName':name}})

def _legacy_digest_payload(raw, deal, kopecks, kind, deadline):
    if 'amount' in deal:
        amount_token = json.dumps(deal['amount'], ensure_ascii=False, allow_nan=False)
    elif kopecks is not None:
        dec = Decimal(kopecks) / Decimal(100)
        if dec == dec.to_integral_value():
            amount_token = f'{int(dec)}.0'
        else:
            amount_token = format(dec.normalize(), 'f')
    else:
        amount_token = 'null'
    return '[' + ', '.join((
        json.dumps(raw, ensure_ascii=False, allow_nan=False),
        amount_token,
        json.dumps(kind, ensure_ascii=False, allow_nan=False),
        json.dumps(deadline, ensure_ascii=False, allow_nan=False),
    )) + ']'


def scan_once():
    """One bounded page, atomic audit scheduling + history + notifications.
    Existing tasks retain consent/approval rules; no browser is required.
    """
    now=rt.stamp()
    with accounts.connection() as db:
        if not db.execute('SELECT 1 FROM watch_policies WHERE enabled=1 AND next_scan<=? LIMIT 1', (now,)).fetchone():
            return False
        accounts.lock(db,'agent_tasks')
        policy=db.execute('SELECT * FROM watch_policies WHERE enabled=1 AND next_scan<=? ORDER BY next_scan,user_id LIMIT 1',(now,)).fetchone()
        if not policy:return False
        uid=policy['user_id'];mode=policy['mode']
        rows=list(db.execute('SELECT id,payload FROM deals WHERE user_id=? AND id>? ORDER BY id LIMIT ?',(uid,policy['cursor'],PAGE)))
        for row in rows:
            deal=json.loads(row['payload']);raw=deal['data']['dsl']
            if not raw.strip():continue  # no contract yet
            kopecks=_deal_kopecks(deal)
            digest=hashlib.sha256(rt.encode([AUDIT_SCHEMA,raw,kopecks,deal['data']['kind'],deal['data']['deadline']]).encode()).hexdigest()
            legacy_raw=_legacy_digest_payload(raw,deal,kopecks,deal['data']['kind'],deal['data']['deadline'])
            legacy=hashlib.sha256(legacy_raw.encode()).hexdigest() if AUDIT_SCHEMA==1 else digest
            if db.execute('SELECT 1 FROM watch_records WHERE user_id=? AND deal_id=? AND digest IN (?,?)',(uid,row['id'],digest,legacy)).fetchone():continue
            outcome='invalid';ident=None
            try:c=parse(raw)
            except (ValueError,TypeError,RecursionError):c=None
            if valid_terms(c) and c['amount']==_deal_kopecks(deal) and c['kind']==deal['data']['kind'] and str(c['deadline'])==deal['data']['deadline'].strip():
                terms={k:c[k] for k in ('kind','amount','deadline')}
                if rt.safe(c,terms):outcome='safe'
                elif type(c.get('version')) is int and c['version']==1 and c.get('initial')=='locked' and len(raw.encode())<=24000:
                    count=rt.active_count(db,uid)
                    if count>=100:continue  # retry on next pass; no silent consumption
                    if mode=='gigachat':
                        used=db.execute("SELECT count(*) AS n FROM watch_records WHERE user_id=? AND outcome='queued_ai' AND created>=?",(uid,now-now%86400)).fetchone()['n']
                        if used>=AI_DAILY_BUDGET or not ai.configured():continue
                    state=rt.new_state(terms,mode,None,c,bilateral=True)
                    state['origin']={'kind':'proactive','deal_id':row['id'],'name':deal['name'],'snapshot_sha256':digest}
                    ident=secrets.token_hex(16)
                    db.execute('INSERT INTO agent_tasks(id,user_id,status,payload,available_at,updated_at) VALUES(?,?,?,?,?,?)',(ident,uid,'queued',rt.encode(state),now,now))
                    outcome='queued_ai' if mode=='gigachat' else 'queued'
            db.execute('INSERT INTO watch_records VALUES(?,?,?,?,?,?)',(uid,row['id'],digest,outcome,ident,now))
            if outcome!='safe':
                title=('Мониторинг: найден дефект, создан автономный аудит: ' if ident else 'Мониторинг: проверьте формат или условия DSL: ')+deal['name']
                db.execute('INSERT INTO activity(user_id,title,created_at) VALUES(?,?,?)',(uid,title[:200],accounts.now()))
        # Cursor survives restarts; next sweep catches changes behind the cursor.
        more=len(rows)==PAGE
        db.execute('UPDATE watch_policies SET cursor=?,next_scan=?,last_scan=?,scanned=scanned+? WHERE user_id=?',(rows[-1]['id'] if more else '',now+1 if more else now+INTERVAL,now,len(rows),uid))
    return True

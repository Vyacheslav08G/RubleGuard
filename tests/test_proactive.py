import json,threading,sys,subprocess
from technical import accounts; from ai_engine import agent_runtime as rt; from ai_engine import proactive; from ai_engine import ai
from technical.engine import compose
from test_accounts import backend,client,person

def register(backend,name):
    a=client(backend);code,r,_=a('/api/account/register',person(name));assert code==201
    return a,r['user']['id']

def imported(a,trap='deadlock',kind='delivery'):
    c=compose(kind,15000000,7,trap)
    code,r,_=a('/api/account/watch/import',{'contract':c,'name':'Test draft'});assert code==201
    return r['deal']

def test_proactive_opt_in_dedup_and_owner(backend,monkeypatch):
    a,uid=register(backend,'watcher');b,other=register(backend,'outsider')
    original=imported(a);imported(a,None);imported(b)
    assert not proactive.scan_once();assert not rt.listing(uid)
    assert a('/api/account/watch/settings',{'enabled':True})[0]==200
    assert proactive.scan_once();tasks=rt.listing(uid);assert len(tasks)==1 and tasks[0]['origin']['kind']=='proactive'
    assert not rt.listing(other) and not b('/api/account/watch')[1]['history']
    assert b('/api/account/agent-tasks/approve',{'id':tasks[0]['id'],'seconds':5})[0]==404
    assert sorted(x['outcome'] for x in proactive.status(uid)['history'])==['queued','safe']
    now=rt.stamp()+60;monkeypatch.setattr(rt,'stamp',lambda:now)
    assert proactive.scan_once();assert len(rt.listing(uid))==1
    assert len(proactive.status(uid)['history'])==2
    for _ in range(12):
        if not rt.run_once():break
    t=rt.listing(uid)[0];assert t['status']=='ready' and t['candidate']==compose('delivery',15000000,7)
    assert t['bilateral'] and a('/api/account/agent-tasks/approve',{'id':t['id'],'seconds':5})[0]==409
    assert original in accounts.list_deals(uid) and not t['monitor']
    assert a('/api/account/watch/settings',{'enabled':False})[0]==200
    imported(a,'double');now+=60;assert not proactive.scan_once();assert len(rt.listing(uid))==1

def test_two_scanners_one_task(backend):
    a,uid=register(backend,'racewatch');imported(a);proactive.settings(uid,True)
    out=[];threads=[threading.Thread(target=lambda:out.append(proactive.scan_once())) for _ in range(2)]
    for t in threads:t.start()
    for t in threads:t.join()
    assert sorted(out)==[False,True] and len(rt.listing(uid))==1

def test_ai_budget_and_no_silent_fallback(backend,monkeypatch):
    a,uid=register(backend,'aiwatch');monkeypatch.setattr(ai,'configured',lambda:True)
    for i in range(6):imported(a)
    proactive.settings(uid,True,'gigachat');proactive.scan_once()
    assert len(rt.listing(uid))==5 and all(t['mode']=='gigachat' and t['require_llm_review'] for t in rt.listing(uid))
    now=rt.stamp()+86400;monkeypatch.setattr(rt,'stamp',lambda:now);monkeypatch.setattr(ai,'configured',lambda:False)
    proactive.scan_once();assert len(rt.listing(uid))==5
    now+=60;monkeypatch.setattr(ai,'configured',lambda:True);proactive.scan_once();assert len(rt.listing(uid))==6

def test_round_robin(backend,monkeypatch):
    a,uid=register(backend,'fairqueue'); now=rt.stamp();monkeypatch.setattr(rt,'stamp',lambda:now)
    ids=[rt.create(uid,{'kind':'delivery','amount':100,'deadline':1,'mode':'offline'})['id'] for _ in range(3)]
    got=[]
    for _ in range(3):
        r=rt.claim();got.append(r['id']);assert rt.save(r,json.loads(r['payload']),'queued')
    assert set(got)==set(ids)

def ready(uid,kind='conditional'):
    ident=rt.create(uid,{'kind':kind,'amount':15000000,'deadline':7,'mode':'offline'})['id']
    for _ in range(12):
        if not rt.run_once():break
    assert next(t for t in rt.listing(uid) if t['id']==ident)['status']=='ready'
    return ident

def test_external_event_rotation_replay_and_privacy(backend):
    a,uid=register(backend,'oracleowner');b,_=register(backend,'oracleother');ident=ready(uid);rt.approve(uid,ident,120)
    assert b('/api/account/agent-tasks/source-key',{'id':ident})[0]==404
    old=a('/api/account/agent-tasks/source-key',{'id':ident})[1]['token'];new=a('/api/account/agent-tasks/source-key',{'id':ident})[1]['token'];assert old!=new
    assert 'source_key_hash' not in rt.listing(uid)[0]['monitor']
    assert new not in json.dumps(rt.listing(uid))
    event={'id':ident,'event_id':'oracle-1'}
    assert b('/api/sandbox/event',event,{'Authorization':'Bearer '+old})[0]==403
    assert b('/api/sandbox/event',event,{'Authorization':'Bearer '+new})[1]['state']=='locked'
    assert rt.run_once();r=rt.listing(uid)[0];assert r['status']=='completed' and r['monitor']['balances']['seller']==15000000
    assert r['monitor']['pending_event']['source']=='scoped_sandbox_oracle'
    assert b('/api/sandbox/event',event,{'Authorization':'Bearer '+new})[1]['duplicate'] is True
    assert b('/api/sandbox/event',{**event,'event_id':'oracle-2'},{'Authorization':'Bearer '+new})[0]==409
    assert not rt.run_once()

def test_periodic_check_and_event_fencing(backend,monkeypatch):
    a,uid=register(backend,'watchactive');ident=ready(uid);now=rt.stamp();monkeypatch.setattr(rt,'stamp',lambda:now)
    rt.approve(uid,ident,120);assert not rt.run_once();now+=30
    assert rt.run_once();r=rt.listing(uid)[0];assert r['status']=='monitoring' and r['monitor']['audit_count']==1 and r['monitor']['state']=='locked'
    token=rt.issue_source_key(uid,ident)['token'];now+=30;old=rt.claim();assert old
    rt.enqueue_event(None,ident,'event-1',token)
    assert not rt.save(old,json.loads(old['payload']),'monitoring')
    assert rt.run_once();assert rt.listing(uid)[0]['monitor']['state']=='paid'

def test_active_monitor_blocks_corruption(backend,monkeypatch):
    a,uid=register(backend,'watchblocked');ident=ready(uid,'delivery');now=rt.stamp();monkeypatch.setattr(rt,'stamp',lambda:now)
    rt.approve(uid,ident,120)
    with accounts.connection() as db:
        row=db.execute('SELECT payload FROM agent_tasks WHERE id=?',(ident,)).fetchone();s=json.loads(row['payload']);s['candidate']['rules'].pop();db.execute('UPDATE agent_tasks SET payload=? WHERE id=?',(rt.encode(s),ident))
    now+=30;assert rt.run_once();r=rt.listing(uid)[0];assert r['status']=='needs_review' and r['monitor']['state']=='locked' and 'заблокировано' in r['error']
    now+=1000;assert not rt.run_once()

def test_worker_proactive_without_browser(tmp_path,monkeypatch):
    db=tmp_path/'worker.db';monkeypatch.setattr(accounts,'DB',db);accounts.init();from technical import platform_extra;platform_extra.init();rt.init()
    uid=accounts.register(person('headless'))['id'];proactive.settings(uid,True);proactive.import_draft(uid,{'contract':compose('service',150000,7,'double')})
    cmd=[sys.executable,'-c',f'from technical import accounts; from pathlib import Path; accounts.DB=Path({str(db)!r}); import worker; worker.main()','--once']
    for _ in range(12):
        subprocess.run(cmd,check=True,timeout=20,capture_output=True)
        tasks=rt.listing(uid)
        if tasks and tasks[0]['status']=='ready':break
    assert len(tasks)==1 and tasks[0]['status']=='ready' and tasks[0]['candidate']==compose('service',150000,7)

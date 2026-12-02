import json
from technical import accounts; from ai_engine import agent_runtime as rt
from test_accounts import backend,client,person
from technical.engine import compose


def owner(backend,name='reliable'):
    a=client(backend);code,r,_=a('/api/account/register',person(name));assert code==201
    return a,r['user']['id']


def make(uid):return rt.create(uid,dict(kind='delivery',amount=10000,deadline=7,mode='offline'))['id']


def test_heartbeat_reclaims_faster_and_fences_old(backend,monkeypatch):
    a,uid=owner(backend);ident=make(uid);now=rt.stamp();monkeypatch.setattr(rt,'stamp',lambda:now)
    old=rt.claim(worker_id='dead');assert old['id']==ident
    now+=rt.HEARTBEAT_TTL-1
    assert rt.claim(worker_id='live') is None
    now+=1
    fresh=rt.claim(worker_id='live');assert fresh['id']==ident and fresh['lease_token']!=old['lease_token']
    assert json.loads(fresh['payload'])['recoveries']==1
    assert not rt.save(old,json.loads(old['payload']),'failed')
    state=json.loads(fresh['payload']);assert rt.save(fresh,state,'queued')
    for _ in range(12):
        if not rt.run_once(worker_id='live'):break
    assert rt.listing(uid)[0]['status']=='ready'


def test_live_heartbeat_prevents_premature_reclaim(backend,monkeypatch):
    a,uid=owner(backend);make(uid);now=rt.stamp();monkeypatch.setattr(rt,'stamp',lambda:now)
    row=rt.claim(worker_id='busy');now+=15;rt.heartbeat('busy');now+=15
    assert rt.claim(worker_id='idle') is None
    assert rt.health()['active_workers']==2
    assert rt.save(row,json.loads(row['payload']),'queued')


def test_archive_owner_and_quota(backend):
    a,uid=owner(backend);b,other=owner(backend,'other')
    ident=make(uid)
    assert a('/api/account/agent-tasks/archive',{'id':ident})[0]==409
    assert b('/api/account/agent-tasks/archive',{'id':ident})[0]==404
    rt.cancel(uid,ident)
    assert a('/api/account/agent-tasks/archive',{'id':ident})[0]==200
    assert a('/api/account/agent-tasks/archive',{'id':ident})[0]==200
    assert a('/api/account/agent-tasks')[1]['tasks']==[]
    archived=a('/api/account/agent-tasks/archive')[1]['tasks'];assert archived[0]['id']==ident and archived[0]['status']=='cancelled'
    assert b('/api/account/agent-tasks/archive')[1]['tasks']==[]
    with accounts.connection() as db:assert rt.active_count(db,uid)==0
    assert make(uid)!=ident


def test_cannot_archive_reserved_money(backend):
    a,uid=owner(backend);ident=make(uid)
    for _ in range(12):
        if not rt.run_once():break
    rt.approve(uid,ident,60)
    assert a('/api/account/agent-tasks/archive',{'id':ident})[0]==409


def test_expired_lease_cannot_commit(backend,monkeypatch):
    a,uid=owner(backend);make(uid);now=rt.stamp();monkeypatch.setattr(rt,'stamp',lambda:now)
    row=rt.claim(worker_id='busy');now+=rt.LEASE
    assert not rt.save(row,json.loads(row['payload']),'ready')
    replacement=rt.claim(worker_id='replacement');assert replacement['id']==row['id']


def test_repeated_worker_crashes_stop_safely(backend,monkeypatch):
    a,uid=owner(backend);make(uid);now=rt.stamp();monkeypatch.setattr(rt,'stamp',lambda:now)
    row=rt.claim(worker_id='crasher');assert row
    for n in range(rt.MAX_RECOVERIES):
        now+=rt.HEARTBEAT_TTL
        row=rt.claim(worker_id='crasher-'+str(n));assert row
    now+=rt.HEARTBEAT_TTL
    assert rt.claim(worker_id='replacement') is None
    t=rt.listing(uid)[0];assert t['status']=='needs_review' and t['recoveries']==rt.MAX_RECOVERIES
    assert 'лимит аварийных' in t['error'] and t['monitor'] is None


def test_recovery_after_simulated_payment_before_commit(backend,monkeypatch):
    a,uid=owner(backend);ident=make(uid);now=rt.stamp();monkeypatch.setattr(rt,'stamp',lambda:now)
    for _ in range(12):
        if not rt.run_once():break
    rt.approve(uid,ident,60);rt.enqueue_event(uid,ident,'unique-event')
    old=rt.claim(worker_id='crasher');state=json.loads(old['payload'])
    assert rt.monitor(state)=='completed' and state['monitor']['state']=='paid'
    # Process died before committing. The replacement replays from the durable event.
    now+=rt.HEARTBEAT_TTL
    assert rt.run_once(worker_id='replacement')
    assert not rt.save(old,state,'completed',notice='duplicate')
    t=rt.listing(uid)[0];assert t['monitor']['balances']=={'escrow':0,'buyer':0,'seller':10000}
    assert t['recoveries']==1 and rt.enqueue_event(uid,ident,'unique-event')['duplicate']
    from technical import platform_extra
    notices=platform_extra.notifications(uid)
    assert sum('виртуальная выплата выполнена' in x['title'] for x in notices)==1
    assert all(x['title']!='duplicate' for x in notices)

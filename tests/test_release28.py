"""Failure recovery and atomic persistence; both SQLite and PostgreSQL fixtures."""
import json
import pytest
from technical import accounts, platform_extra
from technical.engine import compose
from ai_engine import agent_runtime as rt
from test_accounts import backend, client, person
from test_autonomous import owner, task, get, drain


def test_retry_monitor_keeps_confirmed_event_and_fences_other_users(owner, monkeypatch, backend):
    a, uid = owner
    ident = task(uid)
    assert drain(uid)['status'] == 'ready'
    rt.approve(uid, ident, 300)
    rt.enqueue_event(uid, ident, 'confirmed')
    event = get(uid)['monitor']['pending_event']
    due = get(uid)['monitor']['due']
    now = rt.stamp()
    monkeypatch.setattr(rt, 'stamp', lambda: now)
    original = rt.monitor
    def broken(s):
        raise RuntimeError('fault injection')
    monkeypatch.setattr(rt, 'monitor', broken)
    for _ in range(rt.MAX_FAILURES):
        assert rt.run_once()
        now += 100
    assert get(uid)['status'] == 'needs_review'
    b = client(backend)
    assert b('/api/account/register', person('another28'))[0] == 201
    assert b('/api/account/agent-tasks/retry-monitor', {'id': ident})[0] == 404
    assert a('/api/account/agent-tasks/retry-monitor', {'id': ident})[0] == 200
    assert get(uid)['monitor']['pending_event'] == event
    assert get(uid)['monitor']['due'] == due
    assert a('/api/account/agent-tasks/retry-monitor', {'id': ident})[0] == 409
    monkeypatch.setattr(rt, 'monitor', original)
    assert rt.run_once()
    assert get(uid)['monitor']['balances']['seller'] == get(uid)['terms']['amount']
    assert get(uid)['status'] == 'completed' and not rt.run_once()
    assert a('/api/account/agent-tasks/retry-monitor', {'id': ident})[0] == 409
    assert sum('выплата выполнена' in n['title'] for n in platform_extra.notifications(uid)) == 1


def test_deal_and_notification_rollback_together(backend):
    uid=accounts.register(person('atomic28'))['id']
    c=compose('delivery', 150000, 7)
    d={'id':'atomic','name':'Test','amount':1500,'status':'verified','data':{'intent':'test','kind':'delivery','amount':'1500','deadline':'7','trap':'','dsl':json.dumps(c),'dealName':'Test'},'log':''}
    with accounts.connection() as db:
        db.execute('DROP TABLE activity')
    with pytest.raises(accounts.DB_ERRORS):
        accounts.put_deal(uid,d,notify=True)
    assert accounts.list_deals(uid)==[]
    platform_extra.init()
    accounts.put_deal(uid,d,notify=True)
    assert len(accounts.list_deals(uid))==len(platform_extra.notifications(uid))==1

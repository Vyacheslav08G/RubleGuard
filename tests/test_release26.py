"""Regression tests for token recovery, retries and persisted contract integrity."""
import json
from urllib.error import HTTPError
from ai_engine import ai, agent_runtime as rt
from technical.engine import compose
from test_accounts import backend, client, person
from test_autonomous import owner, task, get, drain


def test_cached_token_refreshes_once(monkeypatch):
    monkeypatch.delenv('GIGACHAT_ACCESS_TOKEN', raising=False)
    monkeypatch.setattr(ai, '_token', 'old')
    monkeypatch.setattr(ai, '_until', 123)
    calls = []
    monkeypatch.setattr(ai, 'token', lambda: 'old' if ai._until else 'new')
    def request(url, raw, headers):
        calls.append(headers['Authorization'])
        if len(calls) == 1:
            raise HTTPError(url, 401, 'expired', {}, None)
        return {'choices': []}
    monkeypatch.setattr(ai, 'request', request)
    assert ai.completion({'messages': []}) == {'choices': []}
    assert calls == ['Bearer old', 'Bearer new']


def test_retry_budget_recovers_after_success(owner, monkeypatch):
    _, uid = owner
    task(uid)
    now = rt.stamp()
    monkeypatch.setattr(rt, 'stamp', lambda: now)
    assert rt.run_once(choose=lambda _: 'shell')
    assert get(uid)['failures'] == 1
    now += 100
    assert rt.run_once()
    assert get(uid)['failures'] == 0 and get(uid)['total_failures'] == 1
    assert drain(uid)['status'] == 'ready'


def test_monitor_failure_needs_review_not_fake_payment(owner, monkeypatch):
    _, uid = owner
    ident = task(uid)
    assert drain(uid)['status'] == 'ready'
    rt.approve(uid, ident, 5)
    now = rt.stamp() + 6
    monkeypatch.setattr(rt, 'stamp', lambda: now)
    def broken(*args, **kwargs):
        raise RuntimeError('test fault')
    monkeypatch.setattr(rt, 'monitor', broken)
    for _ in range(rt.MAX_FAILURES):
        assert rt.run_once()
        now += 100
    result = get(uid)
    assert result['status'] == 'needs_review'
    assert result['monitor']['state'] == 'locked'


def test_verified_deal_cannot_change_terms(backend):
    a = client(backend)
    assert a('/api/account/register', person('release26'))[0] == 201
    contract = compose('delivery', 150000, 7)
    deal = {'id': 'release26', 'name': 'Test', 'amount': 1500, 'status': 'verified', 'data': {'intent': 'test', 'kind': 'delivery', 'amount': '1500', 'deadline': '8', 'trap': '', 'dsl': json.dumps(contract), 'dealName': 'Test'}, 'log': ''}
    assert a('/api/account/deals/save', {'deal': deal})[0] == 400
    deal['data']['deadline'] = '7'
    assert a('/api/account/deals/save', {'deal': deal})[0] == 200

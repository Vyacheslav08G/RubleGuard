import json

from ai_engine import agent_runtime as rt, ai
from technical import accounts
from test_accounts import backend, client, person


def checked_deal(backend):
    buyer, seller = client(backend), client(backend)
    status, result, _ = buyer('/api/account/register', person('buyer'))
    assert status == 201
    assert seller('/api/account/guest', {})[0] == 201
    uid = result['user']['id']
    _, talk, _ = buyer('/api/account/interview/start', {'mode': 'offline', 'bilateral': True})
    ident = talk['id']
    terms = {'kind': 'delivery', 'amount': 4500000, 'deadline': 7}
    assert buyer('/api/account/interview/message', {
        'id': ident, 'revision': 0, 'terms': terms, 'auto_prepare': True,
    })[0] == 200
    for _ in range(5):
        assert rt.run_once()
    assert rt.listing(uid)[0]['status'] == 'ready'
    return buyer, seller, ident, uid


def test_buyer_seller_and_code(backend):
    buyer, seller, ident, uid = checked_deal(backend)
    prefix = '/api/account/agent-tasks/'
    approve = {'id': ident, 'seconds': 300}
    assert buyer(prefix+'approve', approve)[0] == 409
    _, invite, _ = buyer(prefix+'invite', {'id': ident})
    credentials = {'id': ident, 'token': invite['token']}
    anon = client(backend)
    other = client(backend)
    assert other('/api/account/guest', {})[0] == 201
    assert anon('/api/agreement/view', credentials)[1]['contract']['amount'] == 4500000
    assert anon('/api/agreement/decision', {**credentials, 'accept': True})[0] == 401
    assert seller('/api/agreement/view', credentials)[1]['contract']['amount'] == 4500000
    assert buyer('/api/agreement/decision', {**credentials, 'accept': True})[0] == 403
    assert buyer(prefix+'approve', approve)[0] == 409
    assert seller('/api/agreement/decision', {**credentials, 'accept': True})[0] == 200
    assert seller('/api/agreement/decision', {**credentials, 'accept': False})[0] == 409
    public = rt.listing(uid)[0]['agreement']
    assert public['sha256'] == invite['agreement']['sha256']
    assert public['seller_bound'] is True
    assert 'token_hash' not in public
    assert buyer(prefix+'approve', {'id': ident, 'seconds': 60})[0] == 409
    assert buyer(prefix+'approve', approve)[0] == 200
    assert buyer(prefix+'delivery-code', {'id': ident})[0] == 409
    assert buyer(prefix+'enqueue-event', {'id': ident, 'event_id': 'skip-code'})[0] == 403
    assert other('/api/agreement/shipped', credentials)[0] == 403
    assert seller('/api/agreement/shipped', credentials)[0] == 200
    _, reply, _ = buyer(prefix+'delivery-code', {'id': ident})
    assert anon(prefix+'confirm-event', {'id': ident, 'code': reply['code']})[0] == 401
    assert seller(prefix+'confirm-event', {'id': ident, 'code': reply['code']})[0] == 404
    assert buyer(prefix+'confirm-event', {'id': ident, 'code': 'wrong'})[0] == 403
    assert buyer(prefix+'confirm-event', {'id': ident, 'code': reply['code']})[0] == 200
    assert buyer(prefix+'confirm-event', {'id': ident, 'code': reply['code']})[0] == 409
    assert rt.run_once()
    assert rt.listing(uid)[0]['monitor']['balances']['seller'] == 4500000


def test_frozen_contract_rejects_changed_terms(backend):
    buyer, seller, ident, _ = checked_deal(backend)
    prefix = '/api/account/agent-tasks/'
    _, invite, _ = buyer(prefix+'invite', {'id': ident})
    assert seller('/api/agreement/decision', {'id': ident, 'token': invite['token'], 'accept': True})[0] == 200
    with accounts.connection() as db:
        state = json.loads(db.execute('SELECT payload FROM agent_tasks WHERE id=?', (ident,)).fetchone()['payload'])
        state['candidate']['amount'] += 1
        state['terms']['amount'] += 1
        db.execute('UPDATE agent_tasks SET payload=? WHERE id=?', (rt.encode(state), ident))
    assert buyer(prefix+'approve', {'id': ident, 'seconds': 300})[0] == 409


def test_expired_seller_access_requires_new_confirmation(backend, monkeypatch):
    buyer, seller, ident, _ = checked_deal(backend)
    prefix = '/api/account/agent-tasks/'
    _, invite, _ = buyer(prefix+'invite', {'id': ident})
    _, confirmation, _ = seller('/api/agreement/decision', {'id': ident, 'token': invite['token'], 'accept': True})
    monkeypatch.setattr(rt, 'stamp', lambda: confirmation['agreement']['expires_at'])
    approve = {'id': ident, 'seconds': 300}
    assert buyer(prefix+'approve', approve)[0] == 409
    _, renewed, _ = buyer(prefix+'invite', {'id': ident})
    assert renewed['token'] != invite['token'] and renewed['agreement']['sha256'] == invite['agreement']['sha256']
    assert buyer(prefix+'approve', approve)[0] == 409
    assert seller('/api/agreement/decision', {'id': ident, 'token': renewed['token'], 'accept': True})[0] == 200
    assert buyer(prefix+'approve', approve)[0] == 200


def test_arbiter_can_only_refund_a_disputed_deal(backend):
    buyer, seller, ident, uid = checked_deal(backend)
    arbiter = client(backend)
    assert arbiter('/api/account/register', person('arbiter'))[0] == 201
    with accounts.connection() as db:
        db.execute('UPDATE users SET is_admin=1 WHERE login=?', ('arbiter',))
    prefix = '/api/account/agent-tasks/'
    _, invite, _ = buyer(prefix+'invite', {'id': ident})
    assert seller('/api/agreement/decision', {'id': ident, 'token': invite['token'], 'accept': True})[0] == 200
    assert buyer(prefix+'approve', {'id': ident, 'seconds': 300})[0] == 200
    assert arbiter(prefix+'arbiter-refund', {'id': ident})[0] == 409
    assert buyer(prefix+'dispute', {'id': ident})[0] == 200
    assert buyer(prefix+'arbiter-refund', {'id': ident})[0] == 403
    assert arbiter(prefix+'arbiter-view', {'id': ident})[1]['state'] == 'disputed'
    assert arbiter(prefix+'arbiter-refund', {'id': ident})[0] == 200
    assert arbiter(prefix+'arbiter-refund', {'id': ident})[0] == 409
    monitor = rt.listing(uid)[0]['monitor']
    assert monitor['balances'] == {'escrow': 0, 'seller': 0, 'buyer': 4500000}
    assert monitor['trace'][-1]['actor'] == 'arbiter'


def test_unavailable_provider_uses_explicit_local_mode(backend, monkeypatch):
    buyer = client(backend)
    assert buyer('/api/account/guest', {})[0] == 201
    monkeypatch.setattr(ai, 'configured', lambda: True)

    def unavailable(*args, **kwargs):
        raise TimeoutError('provider timed out')

    monkeypatch.setattr(ai, 'chat', unavailable)
    _, task, _ = buyer('/api/account/interview/start', {'mode': 'gigachat', 'bilateral': True})
    status, result, _ = buyer('/api/account/interview/message', {
        'id': task['id'], 'revision': 0, 'message': 'Поставка на 45000 рублей, возврат через 7 дней',
        'auto_prepare': True,
    })
    assert status == 200 and result['mode'] == 'offline'
    assert result['interview']['provider_unavailable']
    assert result['status'] == 'queued' and not result['monitor']


def test_interrupted_revision_requires_conditions_to_be_confirmed_again(backend, monkeypatch):
    buyer = client(backend)
    assert buyer('/api/account/guest', {})[0] == 201
    monkeypatch.setattr(ai, 'configured', lambda: True)
    answers = iter((4500000, 9990000))

    def interrupted(*args, **kwargs):
        amount = next(answers, None)
        if amount is None:
            raise TimeoutError('revision unavailable')
        return {'mode':'gigachat','answer':json.dumps({'action':'propose','kind':'delivery','amount':amount,'deadline':7})}

    monkeypatch.setattr(ai, 'chat', interrupted)
    _, task, _ = buyer('/api/account/interview/start', {'mode': 'gigachat', 'bilateral': True})
    status, result, _ = buyer('/api/account/interview/message', {
        'id': task['id'], 'revision': 0, 'message': 'Поставка на 45000 рублей, возврат через 7 дней',
        'auto_prepare': True,
    })
    assert status == 200 and result['mode'] == 'offline'
    assert result['provider_unavailable'] and result['status'] == 'interviewing'
    assert result['risk'] and result['proposal'] is None

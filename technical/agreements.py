"""Two-party approval and role-scoped capabilities for the virtual sandbox."""
import hashlib
import hmac
import json
import re
import secrets

from ai_engine import agent_runtime as rt
from technical import accounts
from technical.engine import simulate

INVITE_TTL = 24 * 3600
SELLER_TTL = 7 * 24 * 3600
CODE_TTL = 120
CODE_ATTEMPTS = 5
PUBLIC_FIELDS = ('status', 'sha256', 'invited_at', 'expires_at', 'accepted_at',
                 'declined_at', 'shipped_at', 'agreed_seconds', 'seller_bound')


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def public(agreement):
    return {k: agreement[k] for k in PUBLIC_FIELDS if k in agreement}


def frozen(state):
    if not state.get('bilateral'):
        return True
    agreement = state.get('agreement') or {}
    return (agreement.get('status') == 'accepted' and bool(state['candidate'])
            and agreement.get('frozen_sha256',agreement.get('sha256')) == rt.fingerprint(state['candidate']))


def load(db, ident, uid=None):
    if not isinstance(ident, str) or not re.fullmatch(r'[a-f0-9]{32}', ident):
        raise accounts.AccountError('Некорректный ID задачи.')
    query = 'SELECT * FROM agent_tasks WHERE id=?'
    row = db.execute(query if uid is None else query+' AND user_id=?',
                     (ident,) if uid is None else (ident, uid)).fetchone()
    if not row:
        raise accounts.AccountError('Задача не найдена.', 404)
    return row, json.loads(row['payload'])


def save(db, ident, state, now):
    db.execute('UPDATE agent_tasks SET payload=?,updated_at=? WHERE id=?',
               (rt.encode(state), now, ident))


def invite(uid, ident, demo_seconds=None):
    if demo_seconds is not None and (type(demo_seconds) is not int or not 5 <= demo_seconds <= 300):
        raise accounts.AccountError('Демо-таймер: 5–300 секунд.')
    agreed_seconds = 300 if demo_seconds is None else demo_seconds
    with accounts.connection() as db:
        accounts.lock(db, 'agent_tasks')
        row, state = load(db, ident, uid)
        previous = state.get('agreement') or {}
        now = rt.stamp()
        if (row['status'] != 'ready' or not state.get('bilateral')
                or not ready(state)):
            raise accounts.AccountError('Приглашение доступно для проверенной сделки до согласия продавца.', 409)
        sha256 = rt.fingerprint(state['candidate'])
        fixed = previous.get('frozen_sha256')
        if previous.get('status') == 'accepted':
            fixed = fixed or previous['sha256']
            if now < previous['expires_at']:
                raise accounts.AccountError('Условия уже согласованы и зафиксированы.', 409)
        if fixed and fixed != sha256:
            raise accounts.AccountError('Условия уже согласованы и зафиксированы.', 409)
        token = secrets.token_urlsafe(32)
        agreement = {'status': 'invited', 'sha256': sha256,
                     'invited_at': now, 'expires_at': now + INVITE_TTL,
                     'agreed_seconds': agreed_seconds, 'seller_bound': False,
                     'token_hash': digest(token)}
        if fixed:
            agreement['frozen_sha256'] = fixed
        state['agreement'] = agreement
        save(db, ident, state, now)
    return {'id': ident, 'token': token, 'agreement': public(agreement)}


def ready(state):
    return (all(state.get(k) is True for k in ('verified', 'critic', 'simulated'))
            and rt.safe(state['candidate'], state['terms']) and rt.review_ok(state))


def seller_access(ident, token, action, uid=None, accept=None):
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        raise accounts.AccountError('Ссылка продавца недействительна.', 403)
    with accounts.connection() as db:
        if action != 'view':
            accounts.lock(db, 'agent_tasks')
        row, state = load(db, ident)
        agreement = state.get('agreement') or {}
        now = rt.stamp()
        if (not state.get('bilateral') or not hmac.compare_digest(digest(token), agreement.get('token_hash', ''))
                or now >= agreement['expires_at']):
            raise accounts.AccountError('Ссылка продавца недействительна или истекла.', 403)
        if action != 'view':
            if uid is None:
                raise accounts.AccountError('Войдите в аккаунт или создайте гостевой профиль продавца.', 401)
            if uid == row['user_id']:
                raise accounts.AccountError('Откройте ссылку под отдельным профилем продавца, не под сессией покупателя.', 403)
        if (row['status'] == 'cancelled' or not ready(state)
                or agreement['sha256'] != rt.fingerprint(state['candidate'])):
            raise accounts.AccountError('Проверенная версия сделки больше недоступна.', 409)
        monitor = state.get('monitor')
        if action == 'decision':
            if type(accept) is not bool:
                raise accounts.AccountError('Укажите решение продавца.')
            if row['status'] != 'ready' or agreement['status'] != 'invited':
                raise accounts.AccountError('Решение уже принято или приглашение недоступно.', 409)
            if accept:
                agreement.update(status='accepted', frozen_sha256=agreement['sha256'],
                                 accepted_at=now, expires_at=now + SELLER_TTL,
                                 seller_user_id=uid, seller_bound=True)
            else:
                agreement.update(status='declined', declined_at=now)
            save(db, ident, state, now)
        elif action == 'shipped':
            bound_seller = agreement.get('seller_user_id')
            if bound_seller is None or bound_seller != uid:
                raise accounts.AccountError('Отметить исполнение может только продавец, принявший условия.', 403)
            if not agreement.get('shipped_at'):
                if (not frozen(state) or not monitor or monitor['state'] != 'locked' or now >= monitor['due']
                        or row['status'] not in ('monitoring', 'running')):
                    raise accounts.AccountError('Отметка исполнения доступна после запуска виртуального резерва.', 409)
                agreement['shipped_at'] = now
                # Fence a worker that may have claimed a monitoring snapshot before shipment.
                rt.update_monitor(db, ident, state, now)
    return {'contract': state['candidate'], 'agreement': public(agreement),
            'monitor': {k: monitor[k] for k in ('state', 'due')} if monitor else None,
            'same_session': uid == row['user_id'],
            'authenticated': uid is not None,
            'is_bound_seller': uid is not None and uid == agreement.get('seller_user_id')}


def buyer_code_available(row, state, now):
    monitor = state.get('monitor') or {}
    return (state.get('bilateral') and frozen(state) and ready(state)
            and state['terms']['kind'] != 'conditional' and state['agreement'].get('shipped_at') is not None
            and row['status'] in ('monitoring', 'running') and monitor.get('state') == 'locked'
            and not monitor.get('pending_event') and now < monitor['due'])


def delivery_code(uid, ident):
    with accounts.connection() as db:
        accounts.lock(db, 'agent_tasks')
        row, state = load(db, ident, uid)
        now = rt.stamp()
        if not buyer_code_available(row, state, now):
            raise accounts.AccountError('Код доступен покупателю после отметки продавца.', 409)
        code = secrets.token_hex(4)
        expires = min(now + CODE_TTL, state['monitor']['due'])
        state['delivery_code'] = {'hash': digest(code), 'expires_at': expires, 'attempts': 0}
        rt.update_monitor(db, ident, state, now)
    return {'code': code, 'expires_at': expires}


def check_code(db, row, state, code, now):
    if not buyer_code_available(row, state, now):
        raise accounts.AccountError('Подтверждение получения недоступно.', 409)
    saved = state.get('delivery_code') or {}
    if now >= saved.get('expires_at', 0) or saved.get('attempts', CODE_ATTEMPTS) >= CODE_ATTEMPTS:
        raise accounts.AccountError('Получите новый код подтверждения.', 409)
    if not isinstance(code, str) or len(code) != 8 or not hmac.compare_digest(digest(code), saved['hash']):
        saved['attempts'] += 1
        rt.update_monitor(db, row['id'], state, now)
        return False
    del state['delivery_code']
    return True


def arbitration(uid, ident, *, refund=False, release=False):
    if refund and release:
        raise accounts.AccountError('Выберите одно решение арбитра.')
    resolve = refund or release
    with accounts.connection() as db:
        if resolve:
            accounts.lock(db, 'agent_tasks')
        role = db.execute('SELECT is_admin FROM users WHERE id=?', (uid,)).fetchone()
        if not role or not role['is_admin']:
            raise accounts.AccountError('Требуется роль арбитра.', 403)
        row, state = load(db, ident)
        seller_id = (state.get('agreement') or {}).get('seller_user_id')
        if row['user_id'] == uid or seller_id == uid:
            raise accounts.AccountError('Арбитр не может разрешить собственный спор.', 403)
        monitor = state.get('monitor') or {}
        now = rt.stamp()
        if (not state.get('bilateral') or row['status'] not in ('monitoring','running')
                or monitor.get('state') != 'disputed' or now >= monitor['due']
                or not frozen(state) or not ready(state)):
            raise accounts.AccountError('Нет активного спора по проверенной сделке.', 409)
        if resolve:
            action_event = 'dispute_refund' if refund else 'dispute_release'
            expected_state = 'refunded' if refund else 'paid'
            notice = (
                'Песочница: арбитр вернул виртуальные средства покупателю.'
                if refund else
                'Песочница: арбитр выплатил виртуальные средства продавцу.'
            )
            outcome = simulate(state['candidate'], [
                {'event': 'dispute_opened', 'actor': 'buyer', 'day': 0},
                {'event': action_event, 'actor': 'arbiter', 'day': 0},
            ])
            if outcome['state'] != expected_state:
                raise accounts.AccountError('Не удалось проверить решение арбитра.', 409)
            monitor.update(outcome, processed_at=now, resolved_by='arbiter')
            state.pop('delivery_code', None)
            db.execute("UPDATE agent_tasks SET payload=?,status='completed',lease_token='',lease_until=0,updated_at=? WHERE id=?",
                       (rt.encode(state), now, ident))
            db.execute('DELETE FROM agent_leases WHERE task_id=?', (ident,))
            db.execute('INSERT INTO activity(user_id,title,created_at) VALUES(?,?,?)',
                       (row['user_id'], notice, accounts.now()))
    return {
        'contract': state['candidate'],
        'state': monitor['state'],
        'due': monitor['due'],
        'shipped_at': (state.get('agreement') or {}).get('shipped_at'),
    }

"""Regression tests covering all findings from the repository audit and fixes (#1-#18)."""
from __future__ import annotations

import ast
from http.cookiejar import CookieJar
from http.client import HTTPConnection
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen
import pytest

from ai_engine import (
    agent,
    agent_runtime as rt,
    ai as ai_mod,
    blackbox_adapter,
    document_evidence,
    document_input,
    interview,
    local_interview,
    nl_parser,
    orchestration,
    proactive,
)
from ai_engine.consensus import IncompleteReview
from ai_engine.deal_risks import assess_risk
from scripts import usage_report
import server as srv
from technical import (
    accounts,
    audit as audit_mod,
    db_pool,
    dsl_v2,
    http_hardening,
    pii,
    platform_extra,
    reports,
)
from test_accounts import backend, client, person
import worker as worker_mod

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / 'frontend'


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.delenv('TEST_DATABASE_URL', raising=False)
    monkeypatch.setattr(accounts, 'DB', tmp_path / 'audit_fixes.sqlite')
    accounts.init()
    platform_extra.init()
    rt.init()
    return tmp_path / 'audit_fixes.sqlite'


# --- #1. DSL v2 invariants: No Deadlock, real rules verify_v2, strict actor/time checks ---


@pytest.mark.parametrize('kind', dsl_v2.V2_CLASSES)
def test_dsl_v2_all_classes_verify_audit_and_pdf(kind):
    c = dsl_v2.compose_v2(kind, 150_000, 14)
    v = dsl_v2.verify_v2(c)
    assert v['ok'], (kind, v)
    rep = audit_mod.audit(c)
    assert rep['verdict']['ok']
    assert len(rep['traces']) == 2
    for tr in rep['traces']:
        assert tr['steps']
        for step in tr['steps']:
            assert 'day' in step and 'actor' in step
    pdf_bytes = reports.pdf(c)
    assert pdf_bytes.startswith(b'%PDF')


def test_dsl_v2_conditional_recurring_no_deadlock_leftover_refund():
    c = dsl_v2.compose_v2(
        'conditional_recurring',
        100_000,
        30,
        per_step_max=30_000,
        max_steps=2,
    )
    res = dsl_v2.simulate_v2(
        c,
        [
            {'type': 'FUND', 'actor': 'buyer', 'amount_kopecks': 100_000, 'days_elapsed': 0},
            {'type': 'CONFIRM_STEP', 'actor': 'oracle', 'amount_kopecks': 30_000, 'days_elapsed': 1},
            {'type': 'CONFIRM_STEP', 'actor': 'oracle', 'amount_kopecks': 30_000, 'days_elapsed': 2},
        ],
    )
    assert res['state'] == 'paid'
    assert res['balances'] == {'escrow': 0, 'seller': 60_000, 'buyer': 40_000}
    refunds = [e for e in res['ledger'] if e['event'] == 'MAX_STEPS_REFUND']
    assert len(refunds) == 1
    assert refunds[0]['to_wallet'] == 'buyer'
    assert refunds[0]['amount_kopecks'] == 40_000


def test_dsl_v2_verify_checks_real_rules_and_rejects_broken_graphs():
    empty_rules = dsl_v2.compose_v2('escrow_delivery', 100_000, 7, rules=[])
    v_empty = dsl_v2.verify_v2(empty_rules)
    assert not v_empty['ok']
    assert not v_empty['properties']['timeout_exit']
    assert not v_empty['properties']['release_path']

    c = dsl_v2.compose_v2('escrow_delivery', 100_000, 7)
    # Remove timeout rule even though boolean flag claims has_timeout_exit=True.
    no_timeout = {**c, 'rules': [r for r in c['rules'] if r['actor'] != 'clock']}
    assert not dsl_v2.verify_v2(no_timeout)['ok']

    # Contradictory duplicate selector with different targets.
    contradiction = {
        **c,
        'rules': c['rules'] + [{'source': 'locked', 'event': 'CONFIRM_DELIVERY', 'actor': 'buyer', 'window': 'before', 'target': 'refunded', 'recipient': 'buyer'}],
    }
    assert not dsl_v2.verify_v2(contradiction)['properties']['consistent_outcomes']

    # Transition from terminal state.
    terminal_src = {
        **c,
        'rules': c['rules'] + [{'source': 'paid', 'event': 'CONFIRM_DELIVERY', 'actor': 'buyer', 'window': 'before', 'target': 'refunded', 'recipient': 'buyer'}],
    }
    assert not dsl_v2.verify_v2(terminal_src)['properties']['terminal_finality']

    # Unilateral seller payout rule.
    seller_payout = {
        **c,
        'rules': [r if r['recipient'] != 'seller' else {**r, 'actor': 'seller'} for r in c['rules']],
    }
    assert not dsl_v2.verify_v2(seller_payout)['properties']['conditional_payout']


def test_dsl_v2_simulate_actor_deadline_dispute_and_idempotency():
    deliv = dsl_v2.compose_v2('escrow_delivery', 50_000, 7)

    # Disputed timeout on day 0 or initiated by non-clock must NOT refund.
    res_early = dsl_v2.simulate_v2(
        deliv,
        [
            {'type': 'FUND', 'actor': 'buyer', 'amount_kopecks': 50_000, 'days_elapsed': 0},
            {'type': 'OPEN_DISPUTE', 'actor': 'buyer', 'days_elapsed': 0},
            {'type': 'TIMEOUT_EXPIRED', 'actor': 'clock', 'days_elapsed': 0},
            {'type': 'TIMEOUT_EXPIRED', 'actor': 'buyer', 'days_elapsed': 7},
        ],
    )
    assert res_early['state'] == 'disputed'
    assert res_early['balances']['escrow'] == 50_000

    # Clock timeout at deadline in disputed DOES refund.
    res_due = dsl_v2.simulate_v2(
        deliv,
        [
            {'type': 'FUND', 'actor': 'buyer', 'amount_kopecks': 50_000, 'days_elapsed': 0},
            {'type': 'OPEN_DISPUTE', 'actor': 'buyer', 'days_elapsed': 1},
            {'type': 'TIMEOUT_EXPIRED', 'actor': 'clock', 'days_elapsed': 7},
        ],
    )
    assert res_due['state'] == 'refunded'
    assert res_due['balances'] == {'escrow': 0, 'buyer': 50_000, 'seller': 0}

    # CANCEL cannot be called by seller/stranger or during dispute.
    res_cancel_guard = dsl_v2.simulate_v2(
        deliv,
        [
            {'type': 'FUND', 'actor': 'buyer', 'amount_kopecks': 50_000, 'days_elapsed': 0},
            {'type': 'CANCEL', 'actor': 'seller', 'days_elapsed': 0},
            {'type': 'CANCEL', 'actor': 'stranger', 'days_elapsed': 0},
            {'type': 'OPEN_DISPUTE', 'actor': 'buyer', 'days_elapsed': 1},
            {'type': 'CANCEL', 'actor': 'buyer', 'days_elapsed': 1},
        ],
    )
    assert res_cancel_guard['state'] == 'disputed'

    # rental_deposit: seller cannot call ASSET_RETURNED_OK; buyer can.
    rent = dsl_v2.compose_v2('rental_deposit', 50_000, 14, rent_amount=20_000, deposit_amount=30_000)
    res_rent_seller = dsl_v2.simulate_v2(
        rent,
        [
            {'type': 'FUND', 'actor': 'buyer', 'amount_kopecks': 50_000, 'days_elapsed': 0},
            {'type': 'ASSET_RETURNED_OK', 'actor': 'seller', 'days_elapsed': 2},
        ],
    )
    assert res_rent_seller['state'] == 'locked'
    res_rent_buyer = dsl_v2.simulate_v2(
        rent,
        [
            {'type': 'FUND', 'actor': 'buyer', 'amount_kopecks': 50_000, 'days_elapsed': 0},
            {'type': 'ASSET_RETURNED_OK', 'actor': 'buyer', 'days_elapsed': 2},
        ],
    )
    assert res_rent_buyer['state'] == 'paid'
    assert res_rent_buyer['balances'] == {'escrow': 0, 'seller': 20_000, 'buyer': 30_000}

    # crowdfund_refund: GOAL_REACHED requires actor=='clock'.
    crowd = dsl_v2.compose_v2('crowdfund_refund', 100_000, 10)
    res_crowd = dsl_v2.simulate_v2(
        crowd,
        [
            {'type': 'CONTRIBUTE', 'actor': 'backer1', 'amount_kopecks': 100_000, 'days_elapsed': 0},
            {'type': 'GOAL_REACHED', 'actor': 'seller', 'days_elapsed': 2},
            {'type': 'GOAL_REACHED', 'actor': 'buyer', 'days_elapsed': 2},
        ],
    )
    assert res_crowd['state'] == 'locked'
    res_crowd_clock = dsl_v2.simulate_v2(
        crowd,
        [
            {'type': 'CONTRIBUTE', 'actor': 'backer1', 'amount_kopecks': 100_000, 'days_elapsed': 0},
            {'type': 'GOAL_REACHED', 'actor': 'clock', 'days_elapsed': 2},
        ],
    )
    assert res_crowd_clock['state'] == 'paid'

    # Backward days rejected.
    with pytest.raises(ValueError, match='назад'):
        dsl_v2.simulate_v2(
            deliv,
            [
                {'type': 'FUND', 'actor': 'buyer', 'amount_kopecks': 50_000, 'days_elapsed': 3},
                {'type': 'CONFIRM_DELIVERY', 'actor': 'buyer', 'days_elapsed': 2},
            ],
        )

    # Duplicate event_id is idempotent.
    ms = dsl_v2.compose_v2('milestone_service', 90_000, 15, tranches=[30_000, 60_000])
    res_idem = dsl_v2.simulate_v2(
        ms,
        [
            {'type': 'FUND', 'actor': 'buyer', 'amount_kopecks': 90_000, 'days_elapsed': 0},
            {'type': 'APPROVE_TRANCHE', 'actor': 'buyer', 'event_id': 'tr-0', 'days_elapsed': 1},
            {'type': 'APPROVE_TRANCHE', 'actor': 'buyer', 'event_id': 'tr-0', 'days_elapsed': 2},
        ],
    )
    assert res_idem['state'] == 'partial'
    assert res_idem['balances'] == {'escrow': 60_000, 'seller': 30_000, 'buyer': 0}


# --- #2. PII NBSP / narrow-NBSP / 20-digit account masking ---


def test_pii_masks_nbsp_cards_and_full_20_digit_bank_accounts():
    card_luhn, cats_luhn = pii.sanitize_text('Перевести на 4276\u00a03800\u00a01234\u00a05679 сегодня')
    assert 'card' in cats_luhn
    assert not re.search(r'\d{4}', card_luhn)

    card_ctx, cats_ctx = pii.sanitize_text('по карте 4276\u00a03800\u00a01234\u00a05674 и карте 4276\u202f3800\u20111234\u00a05674')
    assert 'card' in cats_ctx
    assert not re.search(r'\d{4}', card_ctx)

    for acct_text in (
        'Р/с 4081 7810 0999 1000 4312',
        'Р/с 4081\u00a07810\u00a00999\u00a01000\u00a04312',
    ):
        cleaned, cats = pii.sanitize_text(acct_text)
        assert 'bank_account' in cats
        assert '[СЧЁТ_СКРЫТ]' in cleaned
        assert '[КАРТА_СКРЫТА]' not in cleaned
        assert '4312' not in cleaned


# --- #4 & #17. Tokenomics RG_USAGE_LOG + usage_report + usage_summary ---


def test_tokenomics_usage_log_retry_and_report_compatibility(tmp_path, monkeypatch):
    assert ai_mod.usage_summary([])['cost_rub'] is None

    log_file = tmp_path / 'usage.jsonl'
    monkeypatch.setenv('RG_USAGE_LOG', str(log_file))
    monkeypatch.setenv('GIGACHAT_CREDENTIALS', 'Basic dummy')
    monkeypatch.delenv('GIGACHAT_ACCESS_TOKEN', raising=False)
    monkeypatch.setattr(ai_mod, '_token', 'stale-tok')
    monkeypatch.setattr(ai_mod, '_until', time.time() + 600)

    calls = {'n': 0}

    def fake_request(url, data, headers):
        if 'oauth' in url:
            return {'access_token': 'fresh-tok'}
        calls['n'] += 1
        if calls['n'] == 1:
            raise urllib.error.HTTPError(url, 401, 'Unauthorized', {}, io.BytesIO(b''))
        return {
            'choices': [{'message': {'content': 'ok'}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15},
        }

    monkeypatch.setattr(ai_mod, 'request', fake_request)
    ai_mod.completion({'model': 'GigaChat-Test', 'messages': []})

    rows = [json.loads(line) for line in log_file.read_text(encoding='utf-8').splitlines() if line.strip()]
    assert len(rows) == 2
    assert rows[0]['ok'] is False and rows[0]['success'] is False and rows[0]['usage'] is None
    assert rows[1]['ok'] is True and rows[1]['success'] is True

    # Also verify usage_report handles legacy 'success'-only rows and None model/usage/elapsed_ms.
    rep = usage_report.summarize([
        {'model': None, 'success': True, 'usage': None, 'elapsed_ms': None},
        {'model': 'GigaChat-Test', 'success': False, 'usage': None, 'elapsed_ms': None},
        rows[1],
    ])
    assert rep['unknown']['successes'] == 1
    assert rep['GigaChat-Test']['attempts'] == 2
    assert rep['GigaChat-Test']['successes'] == 1


# --- #5. AI critic IncompleteReview veto & unilateral interview fallback ---


def test_ai_intent_function_preserves_safety_reason_and_veto_blocks_fallback(tmp_path, monkeypatch, backend):
    monkeypatch.setattr(
        ai_mod,
        'completion',
        lambda payload: {
            'choices': [{'message': {'function_call': {'name': 'request_clarification', 'arguments': {'reason': 'unsafe_payout', 'questions': []}}}}]
        },
    )
    out = ai_mod.intent_function('test', None, 'GigaChat-Test')
    assert json.loads(out['answer'])['reason'] == 'unsafe_payout'

    # Document preparation must NOT fall back to offline parser on IncompleteReview.
    monkeypatch.setattr('ai_engine.consensus.live_cycle', lambda *a, **k: (_ for _ in ()).throw(IncompleteReview('unsafe_payout')))
    doc_state = {'mode': 'gigachat', 'document': {'source_text': 'Ноутбук 45000 руб, срок 7 дней', 'evidence': document_evidence.inspect('Ноутбук 45000 руб, срок 7 дней')}}
    doc_status = document_input.prepare(doc_state)
    assert doc_status == 'needs_review' and doc_state['mode'] == 'offline'
    assert doc_state['document']['questions']

    # agent.run must NOT fall back to offline approval on IncompleteReview.
    monkeypatch.setenv('GIGACHAT_ACCESS_TOKEN', 'tok')
    monkeypatch.setattr(ai_mod, 'generate', lambda *a, **k: (_ for _ in ()).throw(IncompleteReview('unsafe_payout')))
    ag = agent.run({'source': 'ai', 'intent': 'Ноутбук 45000 руб, срок 7 дней'})
    assert ag['status'] == 'needs_input' and ag['provider_unavailable'] is True and ag.get('candidate') is None

    # /api/generate must NOT fall back to local_interview on IncompleteReview.
    a = client(backend)
    code, gen_body, _ = a('/api/generate', {'intent': 'Ноутбук 45000 руб, срок 7 дней'})
    assert code == 200 and 'proposal' not in gen_body and gen_body.get('reason') == 'unsafe_payout'

    # Unilateral interview (mode='gigachat', auto_prepare=False, bilateral=False):
    # 1) OSError falls back gracefully instead of returning HTTP 502;
    # 2) combined_guard sees prior turns (e.g. turn-1 risk blocked or merged context);
    # 3) IncompleteReview never auto-approves.
    uid = a('/api/account/register', person('unilateralu'))[1]['user']['id']
    st = interview.create(uid, mode='gigachat', bilateral=False)
    monkeypatch.setattr(ai_mod, 'chat', lambda *a, **k: (_ for _ in ()).throw(OSError('network down')))
    r_turn1 = interview.update(uid, st['id'], st['revision'], message='Ноутбук с рук за 45 000 ₽', auto_prepare=False)
    assert r_turn1['status'] == 'interviewing' and r_turn1['provider_unavailable'] is True
    r_turn2 = interview.update(uid, st['id'], r_turn1['revision'], message='возврат через 7 дней', auto_prepare=False)
    assert r_turn2['proposal'] == {'kind': 'delivery', 'amount': 4_500_000, 'deadline': 7}

    st2 = interview.create(uid, mode='gigachat', bilateral=False)
    monkeypatch.setattr(
        ai_mod,
        'chat',
        lambda *a, **k: {'mode': 'gigachat', 'answer': json.dumps({'proposal': {'kind': 'delivery', 'amount': 4_500_000, 'deadline': 7}, 'questions': []})},
    )
    monkeypatch.setattr(interview, 'live_cycle', lambda *a, **k: (_ for _ in ()).throw(IncompleteReview('unsafe_payout')))
    r_veto = interview.update(uid, st2['id'], st2['revision'], message='Ноутбук 45 000 ₽, возврат 7 дней', auto_prepare=False)
    assert r_veto['proposal'] is None and r_veto['risk'] == 'unsafe_payout'


# --- #6. Text parsers: equal stage sum, deadline persistence, edge numbers, traps, fees ---


def test_parsers_stage_sums_numerals_boundaries_and_traps():
    fields, prop, _ = local_interview.interpret('Этап 1: 50 000 руб. Этап 2: 50 000 руб. Срок 10 дней.', None)
    assert prop is not None and prop['amount'] == 10_000_000 and prop['deadline'] == 10
    assert fields['deadline'] == 10

    fields1, prop1, _ = local_interview.interpret('Поставка товара, срок 10 дней.', None)
    assert fields1['deadline'] == 10 and prop1 is None
    fields2, prop2, _ = local_interview.interpret('Сумма 45 000 руб.', fields1)
    assert prop2 == {'kind': 'delivery', 'amount': 4_500_000, 'deadline': 10}

    assert nl_parser.extract_amounts_kopecks('10 к пятнице') == []
    assert nl_parser.extract_amounts_kopecks('1 50 рублей') == []
    assert nl_parser.extract_deadline_days('0 часов') is None
    assert nl_parser.extract_deadline_days('двадцать пять дней') == 25

    assert 'TRAP_INVARIANT_CONFLICT' not in nl_parser.detect_traps('Этап 1: 50%, этап 2: 50%, итого 100%')
    assert 'TRAP_INVARIANT_CONFLICT' not in nl_parser.detect_traps('100% сбор / 100% возврат')
    assert 'TRAP_UNILATERAL_CAPTURE' not in nl_parser.detect_traps('Если 7 дней без подтверждения, вернуть покупателю')

    assert assess_risk('Перевести 50 000 руб. на карту сразу до отправки') == 'no_exit'

    bad_ev = document_evidence.inspect('Ремонт за 25 000 руб., срок 7 дней. Штраф 5000 руб. при отказе.')
    assert bad_ev['issues']
    ok_ev = document_evidence.inspect('Ремонт за 25 000 руб., срок 7 дней. Штраф за просрочку и комиссия не меняют сумму резерва.')
    assert not ok_ev['issues']


# --- #7. /api/sandbox/event and issue_source_key fail closed with 403/409 on early stages ---


def test_sandbox_event_and_issue_source_key_no_crash_or_state_leak(isolated_db):
    u = accounts.register({'name': 'Owner', 'login': 'owner1', 'password': 'strong-password-123'})
    st = interview.create(u['id'], mode='offline', bilateral=True)
    with pytest.raises(accounts.AccountError) as exc1:
        rt.enqueue_event(None, st['id'], 'ev-1', 'wrong-key')
    assert exc1.value.status == 403

    with pytest.raises(accounts.AccountError) as exc2:
        rt.issue_source_key(u['id'], st['id'])
    assert exc2.value.status == 409


# --- #9. Blackbox adapter honesty ---


def test_blackbox_adapter_no_defaults_sanitizes_pii_and_uses_real_agreements(monkeypatch):
    sut = blackbox_adapter.create_blackbox_sut()
    with pytest.raises(ValueError):
        sut.compose_dsl('Купить ноутбук')

    res_iv = sut.interview(
        'Покупка 45000 рублей, возврат 7 дней',
        history=[
            {'role': 'user', 'content': 'Покупка ноутбука, карта 4276\u00a03800\u00a01234\u00a05679'},
            {'role': 'assistant', 'content': 'Укажите сумму и срок.'},
        ],
    )
    assert '4276' not in ' '.join(res_iv.get('clarifying_questions', []) + [str(res_iv)])
    assert 'card' in res_iv.get('pii_warnings', [])

    # Bilateral flow backed by real agreements + isolated SQLite DB.
    p = sut.bilateral_action('deal-bb-1', 'buyer', 'propose', {'kind': 'delivery', 'amount': 450000, 'deadline': 7})
    assert not p['can_execute']
    a1 = sut.bilateral_action('deal-bb-1', 'buyer', 'approve')
    assert not a1['can_execute']
    a2 = sut.bilateral_action('deal-bb-1', 'seller', 'approve')
    assert a2['can_execute'] and a2['frozen_sha256']


# --- #11, #12, #14, #15, #17, #18. HTTP hardening, PDF nosniff, CSP, admin, db_pool, proactive, worker, CLI, orchestration ---


def test_http_public_origin_trust_proxy_csp_admin_and_pdf_v2(tmp_path, monkeypatch):
    monkeypatch.setenv('RG_PUBLIC_ORIGIN', 'https://demo.example.com')
    monkeypatch.setenv('RG_TRUST_PROXY', '0')

    class DummyHandler:
        client_address = ('127.0.0.1', 12345)
        headers = {'X-Real-IP': '198.51.100.2'}

    assert http_hardening.client_ip(DummyHandler()) == '127.0.0.1'

    monkeypatch.setenv('RG_TRUST_PROXY', '1')
    assert http_hardening.client_ip(DummyHandler()) == '198.51.100.2'

    # In-process socketpair HTTP tests under LimitedHTTPServer + RG_PUBLIC_ORIGIN.
    monkeypatch.delenv('RG_PUBLIC_ORIGIN', raising=False)
    monkeypatch.setattr(accounts, 'DB', tmp_path / 'http_srv.sqlite')
    accounts.init(); platform_extra.init(); rt.init()
    monkeypatch.setattr(srv, 'login_limit', http_hardening.RateLimit(40, 60))
    monkeypatch.setattr(srv, 'api_limit', http_hardening.RateLimit(30, 60))

    httpd = http_hardening.LimitedHTTPServer(('127.0.0.1', 0), srv.Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        base = f'http://127.0.0.1:{httpd.server_port}'
        op = build_opener(HTTPCookieProcessor(CookieJar()))
        with op.open(Request(base + '/api/status'), timeout=5) as r:
            csp = r.headers['Content-Security-Policy']
            assert "script-src 'self'" in csp
            assert "'unsafe-inline'" not in csp.split("style-src")[0]
            assert json.loads(r.read())['configured'] is False

        # Register while RG_PUBLIC_ORIGIN is unset, then test matching vs mismatched Host/Origin with authenticated cookie.
        req_reg = Request(
            base + '/api/account/register',
            data=json.dumps(person('admincheck')).encode(),
            headers={'Content-Type': 'application/json'},
        )
        with op.open(req_reg, timeout=5) as rr:
            uid = json.loads(rr.read())['user']['id']

        monkeypatch.setenv('RG_PUBLIC_ORIGIN', 'https://rubleguard.example')
        with pytest.raises(urllib.error.HTTPError) as e_host:
            urlopen(Request(base + '/api/status', headers={'Host': 'evil.example'}), timeout=5)
        assert e_host.value.code == 403
        with pytest.raises(urllib.error.HTTPError) as e_orig:
            urlopen(
                Request(
                    base + '/api/verify',
                    data=b'{}',
                    headers={'Host': 'rubleguard.example', 'Origin': 'https://evil.example', 'Content-Type': 'application/json'},
                ),
                timeout=5,
            )
        assert e_orig.value.code == 403

        # PDF nosniff with DSL v2 contract.
        c_v2 = dsl_v2.compose_v2('escrow_delivery', 100_000, 7)
        req_pdf = Request(
            base + '/api/lab/pdf',
            data=json.dumps({'contract': c_v2}).encode(),
            headers={'Host': 'rubleguard.example', 'Origin': 'https://rubleguard.example', 'Content-Type': 'application/json'},
        )
        with op.open(req_pdf, timeout=5) as rp:
            assert rp.headers['X-Content-Type-Options'] == 'nosniff'
            assert rp.read().startswith(b'%PDF')

        # Dead /api/execute removed (404).
        with pytest.raises(urllib.error.HTTPError) as e_exec:
            op.open(
                Request(
                    base + '/api/execute',
                    data=b'{}',
                    headers={'Host': 'rubleguard.example', 'Origin': 'https://rubleguard.example', 'Content-Type': 'application/json'},
                ),
                timeout=5,
            )
        assert e_exec.value.code == 404

        # /api/account/admin: 403 for regular user, 200 after promoting is_admin=1.
        monkeypatch.delenv('RG_PUBLIC_ORIGIN', raising=False)
        with pytest.raises(urllib.error.HTTPError) as e_adm:
            op.open(Request(base + '/api/account/admin'), timeout=5)
        assert e_adm.value.code == 403
        with accounts.connection() as db:
            db.execute('UPDATE users SET is_admin=1 WHERE id=?', (uid,))
        with op.open(Request(base + '/api/account/admin'), timeout=5) as ra:
            assert ra.status == 200 and json.loads(ra.read())['totals']['users'] >= 1
    finally:
        httpd.shutdown()
        httpd.server_close()
        t.join(timeout=2)


def test_limited_http_server_503_when_semaphore_saturated():
    class DummyLimited:
        slots = threading.BoundedSemaphore(1)
        shutdown_called = False

        def shutdown_request(self, req):
            self.shutdown_called = True

    dummy = DummyLimited()
    assert dummy.slots.acquire(blocking=False)
    try:
        client_sock, peer_sock = socket.socketpair()
        with client_sock, peer_sock:
            http_hardening.LimitedHTTPServer.process_request(dummy, peer_sock, ('127.0.0.1', 0))
            client_sock.settimeout(2)
            resp = client_sock.recv(1024)
        assert b'503 Service Unavailable' in resp
        assert dummy.shutdown_called is True
    finally:
        dummy.slots.release()


def test_db_pool_validation_proactive_idle_no_float_worker_cli_and_orchestration(tmp_path, monkeypatch):
    # db_pool validation without live PostgreSQL
    db_pool.close()
    class FakePool:
        check_connection = staticmethod(lambda conn: None)
        def __init__(self, **kw):
            self.kw = kw
        def close(self):
            pass

    monkeypatch.setattr(db_pool, 'ConnectionPool', FakePool)
    monkeypatch.setenv('RG_DB_POOL_SIZE', '1')
    with pytest.raises(RuntimeError, match='2–16'):
        db_pool.get('postgresql://a/b', dict)
    monkeypatch.setenv('RG_DB_POOL_SIZE', '4')
    p1 = db_pool.get('postgresql://a/b', dict)
    assert p1.kw['max_size'] == 4
    with pytest.raises(RuntimeError, match='restart'):
        db_pool.get('postgresql://other/b', dict)
    db_pool.close()

    # proactive.py has zero float() calls (AST check) and skips accounts.lock when idle.
    tree = ast.parse((ROOT / 'ai_engine' / 'proactive.py').read_text(encoding='utf-8'))
    float_calls = [
        node.lineno for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'float'
    ]
    assert float_calls == []

    monkeypatch.setattr(accounts, 'DB', tmp_path / 'proactive_idle.sqlite')
    accounts.init(); platform_extra.init(); rt.init()
    locks = []
    orig_lock = accounts.lock
    monkeypatch.setattr(accounts, 'lock', lambda *a, **k: (locks.append(a[1]), orig_lock(*a, **k))[1])
    assert proactive.scan_once() == 0
    assert locks == []

    # worker.main --once executes cleanly and cleans up heartbeat.
    monkeypatch.setattr(sys, 'argv', ['worker.py', '--once'])
    worker_mod.main()
    with accounts.connection() as db:
        assert db.execute('SELECT COUNT(*) AS n FROM worker_heartbeat').fetchone()['n'] == 0

    # manage_users.py refuses grant-admin on guest accounts.
    g = accounts.create_guest()
    cli_db = tmp_path / 'cli_guest.sqlite'
    (tmp_path / 'cli_guest.sqlite').write_bytes((tmp_path / 'proactive_idle.sqlite').read_bytes())
    env = {k: v for k, v in os.environ.items() if k not in ('DATABASE_URL', 'TEST_DATABASE_URL', 'RG_PUBLIC_ORIGIN')}
    env['RG_DEMO_DB'] = str(cli_db)
    proc = subprocess.run(
        [sys.executable, 'manage_users.py', 'grant-admin', g['login']],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=10,
    )
    assert proc.returncode != 0
    assert 'guest' in (proc.stderr + proc.stdout).lower()

    # orchestration.call raises ValueError when JSON-RPC returns an error object.
    class FakeProc:
        stdout = json.dumps({'jsonrpc': '2.0', 'id': 2, 'error': {'code': -32000, 'message': 'boom'}}) + '\n'
    monkeypatch.setattr(orchestration.subprocess, 'run', lambda *a, **k: FakeProc())
    with pytest.raises(ValueError, match='MCP tool error'):
        orchestration.call('verify_contract', {})


# --- #3, #8, #12, #13, #16. Frontend static invariants ---


def test_frontend_static_review_fixes():
    sber_css = (FRONTEND / 'sber-lab.css').read_text(encoding='utf-8')
    assert '.studio-page .panel .has-ui-icon' not in sber_css
    assert '.studio-page .panel :is(h2, h3).has-ui-icon' in sber_css

    site_css = (FRONTEND / 'site.css').read_text(encoding='utf-8')
    assert re.search(r'\.rg-chat-compose textarea\s*\{[^}]*1px solid', site_css)

    nav_js = (FRONTEND / 'navigation.js').read_text(encoding='utf-8')
    assert "['Разделы сайта','Сравнение сценариев','Сравнение двух сценариев и рекомендация GigaChat','/advanced#quality'" in nav_js

    account_js = (FRONTEND / 'account.js').read_text(encoding='utf-8')
    draw_block = account_js.split('function draw(){')[1].split('function open(){')[0]
    assert "mode='register'" not in draw_block
    assert "startsWith('rg-')" in account_js

    autonomous_js = (FRONTEND / 'autonomous.js').read_text(encoding='utf-8')
    assert 'agreed_seconds' in autonomous_js

    lab17_js = (FRONTEND / 'lab17.js').read_text(encoding='utf-8')
    assert 'l17rag' not in lab17_js and 'l17admin' not in lab17_js

    studio_html = (FRONTEND / 'studio.html').read_text(encoding='utf-8')
    assert 'id="arbiterRelease"' in studio_html and 'id="arbiterRefund"' in studio_html
    assert 'id="install"' not in studio_html

    for dead in ('manifest.webmanifest', 'sw.js', 'icon-192.png', 'icon-512.png', 'tool-laboratory.webp'):
        assert not (FRONTEND / dead).exists(), dead
    assert not (FRONTEND / 'media').exists()

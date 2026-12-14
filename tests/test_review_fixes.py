"""Regression tests covering all findings from the independent RubleGuard UX & code review."""
from html.parser import HTMLParser
import json
from pathlib import Path
import re

import pytest

from ai_engine import agent_runtime as rt, interview, nl_parser, proactive
from technical import accounts, email_registration
from technical.engine import compose
from test_accounts import backend, client, person

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / 'frontend'


class _IdAndLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.catalog_hrefs = []
        self._in_catalog = False
        self._dialog_depth = 0

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if 'id' in d:
            self.ids.add(d['id'])
        if tag == 'dialog' and d.get('id') == 'catalog':
            self._in_catalog = True
            self._dialog_depth = 1
        elif self._in_catalog and tag == 'dialog':
            self._dialog_depth += 1
        elif self._in_catalog and tag == 'a' and 'href' in d:
            self.catalog_hrefs.append(d['href'])

    def handle_endtag(self, tag):
        if self._in_catalog and tag == 'dialog':
            self._dialog_depth -= 1
            if self._dialog_depth <= 0:
                self._in_catalog = False


def test_p1_risk_replacement_preserves_recognized_amount_and_requires_confirm(backend):
    a = client(backend)
    assert a('/api/account/guest', {})[0] == 201
    _, talk, _ = a('/api/account/interview/start', {'mode': 'offline', 'bilateral': True})
    ident = talk['id']

    code, r1, _ = a('/api/account/interview/message', {
        'id': ident,
        'revision': 0,
        'message': 'Оплата 80 тыс. рублей без возврата',
        'auto_prepare': True,
    })
    assert code == 200
    assert r1['status'] == 'interviewing'
    assert r1['risk'] == 'no_exit'
    # Recognized amount is 80 000 RUB; kind and deadline must NOT be guessed.
    assert r1['recognized'] == {'amount': 8_000_000}

    # Replacing a risky deal must NOT auto-prepare into queue without a separate confirmation!
    code, r2, _ = a('/api/account/interview/message', {
        'id': ident,
        'revision': r1['revision'],
        'replace_conditions': True,
        'auto_prepare': True,
        'terms': {'kind': 'delivery', 'amount': 8_000_000, 'deadline': 7},
    })
    assert code == 200
    assert r2['status'] == 'interviewing'
    assert r2['proposal'] == {'kind': 'delivery', 'amount': 8_000_000, 'deadline': 7}
    assert r2['replaced_terms']['recognized'] == {'amount': 8_000_000}
    assert not rt.run_once()

    code, r3, _ = a('/api/account/interview/confirm', {'id': ident, 'revision': r2['revision']})
    assert code == 200
    assert r3['status'] == 'queued'
    assert r3['terms'] == {'kind': 'delivery', 'amount': 8_000_000, 'deadline': 7}

    site_js = (FRONTEND / 'site.js').read_text(encoding='utf-8')
    assert 'extractHintAmount' not in site_js
    assert 'extractHintKind' not in site_js


def test_p1_active_guest_cannot_overwrite_own_session(backend):
    buyer = client(backend)
    assert buyer('/api/account/guest', {})[0] == 201
    _, talk, _ = buyer('/api/account/interview/start', {'mode': 'offline', 'bilateral': True})
    ident = talk['id']
    assert buyer('/api/account/interview/message', {
        'id': ident, 'revision': 0,
        'terms': {'kind': 'delivery', 'amount': 4500000, 'deadline': 7},
        'auto_prepare': True,
    })[0] == 200
    for _ in range(6):
        if not rt.run_once():
            break

    # Same browser cookie calling /api/account/guest must be rejected to preserve buyer session.
    code, err, _ = buyer('/api/account/guest', {})
    assert code == 409
    assert 'гостевая сессия' in err['error']
    assert buyer('/api/account/agent-tasks')[1]['tasks'][0]['id'] == ident

    # Separate clean session (e.g. private window) can still create a seller guest session.
    seller = client(backend)
    assert seller('/api/account/guest', {})[0] == 201


def test_p1_compose_detects_kind_conflict_but_allows_ambiguous_descriptions(backend):
    a = client(backend)
    # Explicit delivery text + kind='service' -> 422 conflict, no auto-mutation.
    code, err, _ = a('/api/compose', {
        'kind': 'service',
        'amount': 4_500_000,
        'deadline': 7,
        'intent': 'Поставка товара на 45 000 ₽, срок 7 дней',
    })
    assert code == 422
    assert 'Тип сделки' in err['error']

    # Matching kind='delivery' -> 200.
    code, ok_c, _ = a('/api/compose', {
        'kind': 'delivery',
        'amount': 4_500_000,
        'deadline': 7,
        'intent': 'Поставка товара на 45 000 ₽, срок 7 дней',
    })
    assert code == 200 and ok_c['kind'] == 'delivery'

    # Ambiguous text mentioning both delivery and service -> accepted as chosen kind without auto-switch.
    ambig = 'Доставка и настройка оборудования за 45 000 ₽, срок 7 дней'
    assert nl_parser.detect_explicit_v1_kind(ambig) is None
    for chosen in ('delivery', 'service'):
        st, c, _ = a('/api/compose', {'kind': chosen, 'amount': 4_500_000, 'deadline': 7, 'intent': ambig})
        assert st == 200 and c['kind'] == chosen


def test_p2_guest_prefix_reserved_and_is_guest_column_separates_real_guests(backend, monkeypatch):
    a = client(backend)
    # Regular registration with guest_ prefix must be rejected.
    st, err, _ = a('/api/account/register', person('guest_testreview'))
    assert st == 400
    assert 'guest_' in err['error']

    # Email registration flow also reserves guest_ prefix.
    for k, v in {
        'RG_EMAIL_REQUIRED': '1',
        'RG_EMAIL_CODE_SECRET': 'x' * 64,
        'RG_SMTP_HOST': 'smtp.invalid',
        'RG_SMTP_USER': 'demo',
        'RG_SMTP_PASSWORD': 'test',
        'RG_SMTP_FROM': 'demo@example.org',
    }.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(accounts.AccountError, match='guest_'):
        email_registration.begin({**person('guest_mailtest'), 'email': 'mail@example.org', 'password_confirmation': person('guest_mailtest')['password']})
    monkeypatch.delenv('RG_EMAIL_REQUIRED', raising=False)

    # Pre-existing legacy account starting with guest_ can still log in and has guest=False!
    salt = 'cd' * 16
    pw_hash = accounts.password_digest('legacy-guest-pass-123', salt)
    with accounts.connection() as db:
        db.execute(
            'INSERT INTO users(name,login,salt,password_hash,created_at) VALUES(?,?,?,?,?)',
            ('Legacy Guest Login', 'guest_legacy', salt, pw_hash, accounts.now()),
        )
    st, res, _ = a('/api/account/login', {'login': 'guest_legacy', 'password': 'legacy-guest-pass-123'})
    assert st == 200 and res['user']['guest'] is False

    # Real guest created via /api/account/guest has guest=True and upgrades to guest=False.
    g = client(backend)
    st, gu, _ = g('/api/account/guest', {})
    assert st == 201 and gu['user']['guest'] is True
    st, up, _ = g('/api/account/register', person('normaluser'))
    assert st == 201 and up['user']['id'] == gu['user']['id'] and up['user']['guest'] is False


def test_p2_navigation_and_catalog_targets_exist():
    index_parser = _IdAndLinkParser()
    index_parser.feed((FRONTEND / 'index.html').read_text(encoding='utf-8'))
    studio_parser = _IdAndLinkParser()
    studio_parser.feed((FRONTEND / 'studio.html').read_text(encoding='utf-8'))

    nav_js = (FRONTEND / 'navigation.js').read_text(encoding='utf-8')
    nav_destinations = re.findall(r"'(/(?:advanced)?(?:#[a-zA-Z0-9_-]+)?(?:\?[^']*)?)'", nav_js)
    assert nav_destinations
    for dest in nav_destinations + index_parser.catalog_hrefs:
        path_part, _, frag = dest.partition('#')
        if not frag:
            continue
        if path_part in ('', '/'):
            assert frag in index_parser.ids, f'Missing #{frag} in index.html for target {dest}'
        elif path_part == '/advanced':
            assert frag in studio_parser.ids, f'Missing #{frag} in studio.html for target {dest}'
        else:
            pytest.fail(f'Unexpected navigation target: {dest}')

    assert "['Разделы сайта','Аналитика','Графики синтетического набора','/advanced#quality'" in nav_js
    assert 'Проверить условия сделки' in nav_js


def test_p2_and_section3_ui_css_and_single_kopecks_storage(backend):
    index_html = (FRONTEND / 'index.html').read_text(encoding='utf-8')
    studio_html = (FRONTEND / 'studio.html').read_text(encoding='utf-8')
    lab_css = (FRONTEND / 'sber-lab.css').read_text(encoding='utf-8')

    # P2-3: No incomplete EN switcher on index.html or data-i18n on #benchResult.
    assert 'id="langToggle"' not in index_html
    assert 'id="benchResult" aria-live="polite" data-i18n=' not in index_html

    # Section 3 & P2-4: no inline script logic in studio.html; role="status" present.
    assert '<script src="/studio-core.js' in studio_html
    assert not re.search(r'<script>(?!\s*</script>)', studio_html)
    for status_id in ('message', 'verdict', 'score', 'simStatus', 'auditStatus'):
        assert re.search(rf'id="{status_id}"[^>]*role="status"|role="status"[^>]*id="{status_id}"', studio_html), status_id

    # P2-4: top: 0 must come AFTER inset: auto under max-width: 760px.
    mobile_block = lab_css.split('@media (max-width: 760px)')[1]
    aside_block = mobile_block.split('.studio-page aside.nav {')[1].split('}')[0]
    assert aside_block.index('inset: auto') < aside_block.index('top: 0')

    # Section 3: put_deal stores integer amount_kopecks and no float amount; legacy rows normalize on read.
    a = client(backend)
    uid = a('/api/account/register', person('kopeckuser'))[1]['user']['id']
    c = compose('delivery', 150_000, 7)
    deal = {
        'id': 'kopeck-1',
        'name': 'Kopecks Only',
        'amount': 1500,
        'status': 'verified',
        'data': {'intent': 'test', 'kind': 'delivery', 'amount': '1500', 'deadline': '7', 'trap': '', 'dsl': json.dumps(c), 'dealName': 'Kopecks Only'},
        'log': '',
    }
    saved = accounts.put_deal(uid, deal)
    assert saved['amount_kopecks'] == 150_000
    assert 'amount' not in saved

    # Insert a legacy row that only has float 'amount' and verify list_deals + proactive handle both cleanly.
    legacy_payload = {
        'id': 'legacy-1',
        'name': 'Legacy Deal',
        'amount': 2500.5,
        'status': 'draft',
        'data': {'intent': 'test', 'kind': 'delivery', 'amount': '2500.5', 'deadline': '7', 'trap': '', 'dsl': json.dumps(compose('delivery', 250_050, 7, 'deadlock')), 'dealName': 'Legacy Deal'},
        'updated': accounts.now(),
        'log': '',
    }
    with accounts.connection() as db:
        db.execute('INSERT INTO deals VALUES(?,?,?,?)', (uid, 'legacy-1', json.dumps(legacy_payload), accounts.now()))
    listed = {d['id']: d for d in accounts.list_deals(uid)}
    assert listed['kopeck-1']['amount_kopecks'] == 150_000 and 'amount' not in listed['kopeck-1']
    assert listed['legacy-1']['amount_kopecks'] == 250_050 and 'amount' not in listed['legacy-1']

    proactive.settings(uid, True, 'offline')
    assert proactive.scan_once()
    hist = {h['deal_id']: h for h in proactive.status(uid)['history']}
    assert hist['kopeck-1']['outcome'] == 'safe'
    assert hist['legacy-1']['outcome'] == 'queued'

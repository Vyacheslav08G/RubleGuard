"""Comprehensive regression suite covering CODE_REVIEW findings C-1..C-5, H-1..H-8, M-1..M-5."""
import base64
from decimal import Decimal
import io
import json
import types
import zipfile

import pytest

from ai_engine import agent, agent_runtime as rt, ai, document_evidence, document_input, interview
from ai_engine.deal_risks import assess_risk
from ai_engine.experiment import parse
from ai_engine.local_interview import interpret
import critic_benchmark as cb
from technical import accounts, agreements, dsl_v2, pii
from technical.audit import repair
from technical.engine import compose, simulate, verify
from technical.http_hardening import client_ip
from test_accounts import backend, client, person


def test_c2_pii_sanitization_and_no_false_positives():
    dirty = (
        "Оплата по карте 4276 3800 1234 5674, счет 40817810099910004312, "
        "паспорт 6512 482910, СНИЛС 112-233-445 95 на сумму 150 000 рублей."
    )
    clean, cats = pii.sanitize_text(dirty)
    assert set(cats) == {"card", "bank_account", "passport", "snils"}
    assert "4276" not in clean and "40817810" not in clean and "6512 482910" not in clean and "112-233-445" not in clean
    assert "150 000 рублей" in clean

    benign = "Договор № 12-34 от 2026-12-10 на сумму 150 000 рублей, срок 14 дней."
    clean_b, cats_b = pii.sanitize_text(benign)
    assert cats_b == [] and clean_b == benign


def test_compact_snils_needs_context():
    for text in ("СНИЛС 00000000000", "снилс № 00000000000", "СНИЛС_00000000000.txt"):
        clean, cats = pii.sanitize_text(text)
        assert cats == ["snils"] and "00000000000" not in clean
        assert pii.sanitize_text(clean) == (clean, [])
    ordinary = "Заказ 00000000000 на 10000000000 рублей, СНИЛС 000000000000"
    assert pii.sanitize_text(ordinary) == (ordinary, [])


def test_private_dsl_rejected_before_task_or_deal_write(backend):
    api = client(backend)
    uid = api("/api/account/guest", {})[1]["user"]["id"]
    terms = dict(kind="delivery", amount=150000, deadline=7)
    draft = compose("delivery", 150000, 7)
    private = "паспорт РФ 0000 000000"
    for extra in ({"note": private}, {"nested": [{private: "test"}]}):
        code, body, _ = api("/api/account/agent-tasks/create", dict(terms, mode="offline", draft={**draft, **extra}))
        assert code == 422 and "000000" not in str(body)
    draft["rules"][0]["event"] = private
    file = base64.b64encode(json.dumps(draft).encode()).decode()
    assert api("/api/account/agent-tasks/document", dict(name="test.json", file=file, mode="offline"))[0] == 422
    assert rt.listing(uid) == []

    data = dict(intent=private, kind="delivery", amount="1500", deadline="7", trap=private, dealName="demo")
    deal = dict(id="draft", name="demo", amount_kopecks=150000, status="draft", data=data)
    for raw in (private, json.dumps(draft), json.dumps(draft)[:-1]):
        data["dsl"] = raw
        assert api("/api/account/deals/save", {"deal": deal})[0] == 422
    assert accounts.list_deals(uid) == []
    data["dsl"] = '{"incomplete":'
    assert api("/api/account/deals/save", {"deal": deal})[0] == 200
    saved = accounts.list_deals(uid)[0]
    assert "000000" not in str(saved) and saved["data"]["dsl"] == data["dsl"]
    assert saved["amount_kopecks"] == 150000


def test_filename_masked_for_all_document_paths(backend):
    api = client(backend)
    uid = api("/api/account/guest", {})[1]["user"]["id"]
    files = {"txt": "Поставка на 1500 рублей, возврат через 7 дней",
             "json": json.dumps(compose("delivery", 150000, 7)),
             "csv": "kind,amount_kopecks,deadline_days\ndelivery,150000,7"}
    for ext, content in files.items():
        code, task, _ = api("/api/account/agent-tasks/document", {
            "name": "паспорт_РФ_0000_000000." + ext, "mode": "offline",
            "file": base64.b64encode(content.encode()).decode(), "message": "СНИЛС 00000000000",
        })
        assert code == 201 and "000000" not in str(task["document"])
        assert task["document"]["name"].endswith("." + ext)
        assert task["document"]["pii_masked"] == ["passport", "snils"]
    assert all("000000" not in str(t["document"]) for t in rt.listing(uid))


def test_c2_runtime_and_ai_sanitize_pii(backend, monkeypatch):
    api = client(backend)
    uid = api("/api/account/register", person("piicheck"))[1]["user"]["id"]
    _, talk, _ = api("/api/account/interview/start", {"mode": "offline", "bilateral": True})
    code, res, _ = api("/api/account/interview/message", {
        "id": talk["id"], "revision": 0,
        "message": "Поставка на 45000 рублей, карта 4276 3800 1234 5674, возврат 7 дней",
        "auto_prepare": True,
    })
    assert code == 200
    assert "card" in res["pii_warnings"]
    stored = rt.listing(uid)[0]
    assert "4276" not in json.dumps(stored, ensure_ascii=False)

    captured = []
    monkeypatch.setattr(ai, "configured", lambda: True)
    monkeypatch.setattr(ai, "token", lambda: "tok")
    monkeypatch.setattr(ai, "request", lambda url, data, headers: captured.append(json.loads(data)) or {"choices": [{"message": {"content": "ok"}}]})
    ai.completion({"model": "GigaChat-3-Lightning", "messages": [{"role": "user", "content": "Паспорт 6512 482910 за 1000 руб"}]})
    assert "6512 482910" not in json.dumps(captured, ensure_ascii=False)


def test_c1_arbiter_symmetrical_release_and_dispute_grace(backend, monkeypatch):
    buyer, seller, arbiter = client(backend), client(backend), client(backend)
    uid = buyer("/api/account/register", person("c1buyer"))[1]["user"]["id"]
    assert seller("/api/account/guest", {})[0] == 201
    assert arbiter("/api/account/register", person("c1arbiter"))[0] == 201
    with accounts.connection() as db:
        db.execute("UPDATE users SET is_admin=1 WHERE login=?", ("c1arbiter",))

    _, talk, _ = buyer("/api/account/interview/start", {"mode": "offline", "bilateral": True})
    ident = talk["id"]
    assert buyer("/api/account/interview/message", {"id": ident, "revision": 0, "terms": {"kind": "delivery", "amount": 2500000, "deadline": 7}, "auto_prepare": True})[0] == 200
    for _ in range(6):
        if not rt.run_once():
            break
    _, inv, _ = buyer("/api/account/agent-tasks/invite", {"id": ident, "demo_seconds": 60})
    assert seller("/api/agreement/decision", {"id": ident, "token": inv["token"], "accept": True})[0] == 200
    now = 1_700_000_000
    monkeypatch.setattr(rt, "stamp", lambda: now)
    assert buyer("/api/account/agent-tasks/approve", {"id": ident, "seconds": 60})[0] == 200
    assert seller("/api/agreement/shipped", {"id": ident, "token": inv["token"]})[0] == 200
    now += 59  # 1 second before deadline!
    assert buyer("/api/account/agent-tasks/dispute", {"id": ident})[0] == 200
    view = arbiter("/api/account/agent-tasks/arbiter-view", {"id": ident})[1]
    assert view["due"] >= now + rt.ARBITRATION_GRACE and view["shipped_at"] is not None
    assert arbiter("/api/account/agent-tasks/arbiter-release", {"id": ident})[0] == 200
    task = rt.listing(uid)[0]
    assert task["monitor"]["state"] == "paid"
    assert task["monitor"]["balances"]["seller"] == 2500000


def test_c3_trusted_proxy_client_ip(monkeypatch):
    monkeypatch.setenv("RG_TRUST_PROXY", "1")
    req = types.SimpleNamespace(
        client_address=("172.18.0.5", 12345),
        headers={"X-Real-IP": "198.51.100.42", "X-Forwarded-For": "203.0.113.1, 198.51.100.42"},
    )
    assert client_ip(req) == "198.51.100.42"
    monkeypatch.delenv("RG_TRUST_PROXY")
    monkeypatch.delenv("RG_PUBLIC_ORIGIN", raising=False)
    assert client_ip(req) == "172.18.0.5"


def test_c4_error_reduction_metric():
    rows = [dict(baseline_ok=True, cycle_ok=True)] * 8 + [dict(baseline_ok=False, cycle_ok=True)] + [dict(baseline_ok=False, cycle_ok=False)]
    r = cb.measure(rows)
    assert r["relative_error_reduction_pct"] == 50.0
    assert r["target_error_reduction_25"] is True


def test_c5_offline_natural_russian_phrases():
    for phrase in (
        "Ноутбук 45 000 ₽, возврат 7 дней",
        "Ремонт за 25 000 руб, 14 дней",
        "Аренда проектора на 10 000 рублей, возврат завтра",
    ):
        _, terms, qs = interpret(phrase, None)
        assert terms is not None and not qs, (phrase, qs)


def test_h1_repair_never_flips_refundable_deposit():
    refundable = {
        "version": 1, "kind": "deposit", "amount": 500000, "deadline": 7, "initial": "locked",
        "rules": [
            {"source": "locked", "event": "asset_returned", "actor": "buyer", "window": "before", "target": "refunded", "recipient": "buyer"},
            {"source": "locked", "event": "timeout", "actor": "clock", "window": "after", "target": "refunded", "recipient": "buyer"},
        ],
    }
    with pytest.raises(ValueError, match="Уточните"):
        repair(refundable)


def test_h2_realistic_contracts_and_equal_stages():
    text = (
        "Договор поставки № 12-34 от 2026-12-10\n"
        "Штраф за просрочку и комиссия не меняют сумму резерва.\n"
        "Этап 1: 50 000 рублей\n"
        "Этап 2: 50 000 рублей\n"
        "Срок возврата 14 дней."
    )
    ev = document_evidence.inspect(document_evidence.normalize(text))
    assert not ev["issues"]
    assert ev["stage_sum"] == 10_000_000
    assert document_evidence.matches({"kind": "milestone", "amount": 10_000_000, "deadline": 14}, ev)


def test_h4_guest_upgrade_preserves_deals_and_tasks(backend):
    a = client(backend)
    st, g, _ = a("/api/account/guest", {})
    assert st == 201
    guest_id = g["user"]["id"]
    _, talk, _ = a("/api/account/interview/start", {"mode": "offline", "bilateral": True})
    assert a("/api/account/interview/message", {"id": talk["id"], "revision": 0, "message": "Ноутбук 45 000 ₽, возврат 7 дней", "auto_prepare": True})[0] == 200
    c = compose("delivery", 4500000, 7)
    deal = {"id": "g-deal", "name": "Guest Deal", "amount": 45000, "status": "verified", "data": {"intent": "t", "kind": "delivery", "amount": "45000", "deadline": "7", "trap": "", "dsl": json.dumps(c), "dealName": "Guest Deal"}, "log": ""}
    assert a("/api/account/deals/save", {"deal": deal})[0] == 200
    st, reg, _ = a("/api/account/register", person("upgraded_user"))
    assert st == 201 and reg["user"]["id"] == guest_id and reg["user"]["guest"] is False
    assert len(a("/api/account/agent-tasks")[1]["tasks"]) == 1
    assert len(a("/api/account/deals")[1]["deals"]) == 1


def test_h5_h6_compose_drift_and_two_turn_risk(backend):
    a = client(backend)
    assert a("/api/compose", {"kind": "delivery", "amount": 1500000, "deadline": 7, "intent": "скинуть 45 000 ₽ на карту до отправки"})[0] == 422
    assert a("/api/compose", {"kind": "delivery", "amount": 1500000, "deadline": 7, "intent": "Оплата 45 000 ₽, 7 дней"})[0] == 422
    assert assess_risk("Продавец передаст чек после оплаты товара.") is None

    uid = a("/api/account/register", person("twoturn"))[1]["user"]["id"]
    ident = interview.create(uid, "offline")["id"]
    r0 = interview.update(uid, ident, 0, "Поставка на 45000 рублей")
    assert r0["proposal"] is None
    r1 = interview.update(uid, ident, 1, "отгрузка только после полной оплаты, 7 дней")
    assert r1["risk"] == "circular" and r1["proposal"] is None


def test_h7_h8_fallback_and_ip_scoped_login(backend, monkeypatch, tmp_path):
    a = client(backend)
    a("/api/account/register", person("h7user"))
    monkeypatch.setattr(ai, "configured", lambda: True)
    monkeypatch.setattr(ai, "chat", lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError("slow")))
    st, res, _ = a("/api/generate", {"intent": "Ноутбук 45 000 ₽, возврат 7 дней"})
    assert st == 200 and res["mode"] == "offline" and res["provider_unavailable"] is True and res["proposal"]["amount"] == 4500000

    assert agent.run({"source": "ai", "intent": "Ноутбук 45 000 ₽, возврат 7 дней"})["mode"] == "offline"

    monkeypatch.setattr(accounts, "DB", tmp_path / "ip_rate.sqlite3")
    accounts.init()
    accounts.register(person("real_arbiter"))
    for _ in range(8):
        with pytest.raises(accounts.AccountError) as exc:
            accounts.authenticate("login", {"login": "real_arbiter", "password": "wrong-password-123"}, client_ip="198.51.100.1")
        assert exc.value.status == 401
    with pytest.raises(accounts.AccountError) as exc:
        accounts.authenticate("login", {"login": "real_arbiter", "password": "wrong-password-123"}, client_ip="198.51.100.1")
    assert exc.value.status == 429
    # Legitimate user on another IP can still log in cleanly!
    assert accounts.authenticate("login", person("real_arbiter"), client_ip="203.0.113.9")["login"] == "real_arbiter"


def test_m1_m3_m4_m5_dsl_v2_and_parsers(backend):
    # M-1: paid snapshot without log rejected; amount_kopecks stored as int
    a = client(backend)
    a("/api/account/register", person("m1user"))
    c = compose("delivery", 150000, 7)
    bad = {"id": "m1", "name": "Fake Paid", "amount": 1500, "status": "paid", "data": {"intent": "t", "kind": "delivery", "amount": "1500", "deadline": "7", "trap": "", "dsl": json.dumps(c), "dealName": "Fake Paid"}, "log": ""}
    assert a("/api/account/deals/save", {"deal": bad})[0] == 400

    # M-3: balanced JSON extraction
    assert parse("Вот контракт:\n```json\n{\"kind\":\"delivery\"}\n```\nСпасибо.") == {"kind": "delivery"}

    # M-4: DSL v2 rental deposit returns deposit to buyer & supports arbiter split
    rental = dsl_v2.compose_v2("rental_deposit", 1000000, 3, rent_amount=300000, deposit_amount=700000)
    assert verify(rental)["ok"]
    r_ok = simulate(rental, [{"type": "FUND", "actor": "buyer"}, {"type": "ASSET_RETURNED_OK", "actor": "buyer"}])
    assert r_ok["balances"] == {"escrow": 0, "buyer": 700000, "seller": 300000}
    r_split = simulate(rental, [{"type": "FUND", "actor": "buyer"}, {"type": "OPEN_DISPUTE", "actor": "buyer"}, {"type": "ARBITER_SPLIT", "actor": "arbiter", "damage_kopecks": 200000}])
    assert r_split["balances"] == {"escrow": 0, "buyer": 500000, "seller": 500000}

    # M-5: Postgres quote-aware splitter + Zip bomb stream check
    assert accounts._pg_placeholders("SELECT '?' AS q, id FROM t WHERE a=?") == "SELECT '?' AS q, id FROM t WHERE a=%s"
    assert accounts._split_statements("SELECT 'a;b'; SELECT 1;") == ["SELECT 'a;b'", "SELECT 1"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "x" * (document_input.MAX_XML + 100))
    with pytest.raises(ValueError, match="XML too large"):
        document_input.extract(".docx", buf.getvalue())

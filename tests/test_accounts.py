import json
import os
import uuid
import threading
from urllib.request import build_opener, HTTPCookieProcessor, Request
from urllib.error import HTTPError
from http.cookiejar import CookieJar
import pytest
from technical import accounts
from server import Handler, ThreadingHTTPServer
from technical.engine import compose

@pytest.fixture(params=['sqlite','postgres'])
def backend(tmp_path, monkeypatch, request):
    import server
    from technical.http_hardening import RateLimit
    monkeypatch.setattr(server,'login_limit',RateLimit(40,60))
    monkeypatch.setattr(server,'guest_limit',RateLimit(20,300))
    monkeypatch.setattr(server,'api_limit',RateLimit(30,60))
    schema=None
    if request.param=='postgres':
        dsn=os.getenv('TEST_DATABASE_URL')
        if not dsn: pytest.skip('No PostgreSQL test server configured')
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo
        schema='rg_test_'+uuid.uuid4().hex
        with psycopg.connect(dsn) as conn: conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        monkeypatch.setenv('DATABASE_URL',make_conninfo(dsn,options='-c search_path='+schema))
        monkeypatch.setattr(accounts,'DB',None)
    else: monkeypatch.setattr(accounts,'DB',tmp_path/'db.sqlite3')
    accounts.init()
    from technical import platform_extra; from ai_engine import agent_runtime; platform_extra.init(); agent_runtime.init()
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    yield f'http://127.0.0.1:{server.server_port}'
    server.shutdown();server.server_close();t.join()
    if schema:
        with psycopg.connect(dsn) as conn: conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))

def client(base):
    op=build_opener(HTTPCookieProcessor(CookieJar()))
    def call(path,data=None,headers=None,raw=False):
        h={'Content-Type':'application/json',**(headers or {})}
        req=Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=h)
        try:r=op.open(req,timeout=5)
        except HTTPError as e:r=e
        with r: status,j,hdr=r.status,json.loads(r.read()),dict(r.headers)
        return status,j,hdr
    return call

def person(name):return {'name':name,'login':name,'password':'demo-password-123'}

def test_registration_sessions_and_privacy(backend):
    a,b=client(backend),client(backend)
    assert a('/api/account/deals')[0]==401
    status,result,headers=a('/api/account/register',person('alice'))
    assert status==201 and 'password_hash' not in result['user']
    assert 'HttpOnly' in headers['Set-Cookie'] and 'SameSite=Strict' in headers['Set-Cookie']
    assert a('/api/account/me')[1]['user']['name']=='alice'
    assert b('/api/account/register',person('bob'))[0]==201
    assert b('/api/account/register',person('alice'))[0] in (409,429)
    c=compose('delivery',150000,7)
    entry={'id':'demo-1','name':'Test','amount':1500,'status':'verified','data':{'intent':'test','kind':'delivery','amount':'1500','deadline':'7','trap':'','dsl':json.dumps(c),'dealName':'Test'},'log':''}
    assert a('/api/account/deals/save',{'deal':entry})[0]==200
    assert len(a('/api/account/deals')[1]['deals'])==1
    assert b('/api/account/deals')[1]['deals']==[]
    assert b('/api/account/deals/delete',{'id':'demo-1'})[1]['deleted'] is False
    assert len(a('/api/account/deals')[1]['deals'])==1
    assert a('/api/account/logout',{})[0]==200
    assert a('/api/account/deals')[0]==401
    assert a('/api/account/login',{'login':'alice','password':'wrong-password'})[0] in (401,429)
    assert a('/api/account/login',person('alice'))[0]==200
    assert len(a('/api/account/deals')[1]['deals'])==1
    assert a('/api/account/deals/delete',{'id':'demo-1'})[1]['deleted'] is True
    assert a('/api/account/deals')[1]['deals']==[]

def test_password_and_token_not_plaintext(backend):
    a=client(backend); status,_,headers=a('/api/account/register',person('alice'));assert status==201
    token=headers['Set-Cookie'].split(';')[0].split('=',1)[1]
    with accounts.connection() as db:
        row=db.execute('SELECT * FROM users').fetchone();s=db.execute('SELECT * FROM sessions').fetchone()
        assert row['password_hash']!=person('alice')['password'] and len(row['salt'])==32
        assert s['token_hash']!=token and accounts.who(token)['name']=='alice'
    a('/api/account/logout',{});assert accounts.who(token) is None

def test_reject_cross_origin(backend):
    a=client(backend)
    assert a('/api/account/register',person('alice'),{'Origin':'https://other.test'})[0]==403


def test_direct_login_no_otp(backend):
    a=client(backend)
    st,r,h=a('/api/account/register',person('eve'))
    assert st==201 and 'challenge' not in r and 'Set-Cookie' in h
    assert a('/api/account/logout',{})[0]==200
    st,r,h=a('/api/account/login',person('eve'))
    assert st==200 and 'challenge' not in r and 'Set-Cookie' in h
    assert a('/api/account/confirm',{})[0]==404

def test_invalid_username(backend):
    a=client(backend)
    assert a('/api/account/register',{**person('eve'),'login':'@bad'})[0]==400

def test_agent_http(backend):
    a=client(backend); st,r,_=a('/api/agent',{'kind':'service','amount':4500000,'deadline':14,'trap':'double'})
    assert st==200 and r['status']=='ready' and not r['before']['ok'] and r['after']['ok']


def test_new_password_security_and_legacy_migration(backend):
    a=client(backend)
    assert a('/api/account/register',dict(person('weak'),password='123456789012'))[0]==400
    assert a('/api/account/register',dict(person('mismatch'),password_confirmation='wrong'))[0]==400
    assert a('/api/account/register',dict(person('strong'),password_confirmation=person('strong')['password']))[0]==201
    assert a('/api/account/register',person('strongtwo'))[0]==201
    with accounts.connection() as db:
        rows=list(db.execute("SELECT salt,password_hash FROM users WHERE login IN (?,?)",('strong','strongtwo')))
        assert len(rows)==2 and all(r['password_hash'].startswith('scrypt-v1:') for r in rows)
        assert rows[0]['salt']!=rows[1]['salt'] and rows[0]['password_hash']!=rows[1]['password_hash']
        salt='ab'*16
        legacy=accounts.digest('legacy-pass-123',salt)
        db.execute('INSERT INTO users(name,login,salt,password_hash,created_at) VALUES(?,?,?,?,?)',('Legacy','legacy',salt,legacy,accounts.now()))
    assert a('/api/account/login',{'login':'legacy','password':'wrong-password'})[0]==401
    with accounts.connection() as db:
        assert db.execute('SELECT password_hash FROM users WHERE login=?',('legacy',)).fetchone()['password_hash']==legacy
    assert a('/api/account/login',{'login':'legacy','password':'legacy-pass-123'})[0]==200
    with accounts.connection() as db:
        upgraded=db.execute('SELECT salt,password_hash FROM users WHERE login=?',('legacy',)).fetchone()
        assert upgraded['salt']!=salt and upgraded['password_hash'].startswith('scrypt-v1:')
    assert a('/api/account/login',{'login':'legacy','password':'legacy-pass-123'})[0]==200


def test_guest_demo_session(backend):
    a,b=client(backend),client(backend)
    st,r,h=a('/api/account/guest',{})
    assert st==201 and r['guest'] is True and r['user']['guest'] is True
    assert r['user']['login'].startswith('guest_')
    assert 'HttpOnly' in h['Set-Cookie'] and 'SameSite=Strict' in h['Set-Cookie']
    me=a('/api/account/me')[1]
    assert me['user']['login']==r['user']['login'] and me['user']['guest'] is True
    # Guest account cannot be logged into with a password
    assert b('/api/account/login',{'login':r['user']['login'],'password':'demo-password-123'})[0]==401
    # Guest sessions are isolated from each other
    st2,r2,_=b('/api/account/guest',{})
    assert st2==201 and r2['user']['id']!=r['user']['id']
    assert a('/api/account/interview/start',{'mode':'offline'})[0]==201
    assert len(a('/api/account/agent-tasks')[1]['tasks'])==1
    assert len(b('/api/account/agent-tasks')[1]['tasks'])==0
    assert a('/api/account/logout',{})[0]==200
    assert a('/api/account/me')[1]['user'] is None


def test_account_module_no_duplicate_functions():
    import ast
    from pathlib import Path
    tree=ast.parse(Path(accounts.__file__).read_text(encoding='utf-8'))
    names=[node.name for node in tree.body if isinstance(node,(ast.FunctionDef,ast.ClassDef))]
    assert len(names)==len(set(names)), 'Duplicate module definitions override security checks'

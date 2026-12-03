import pytest
from technical import accounts, email_registration as er
from test_accounts import backend, client, person

@pytest.fixture
def mail(monkeypatch):
    for k,v in {'RG_EMAIL_REQUIRED':'1','RG_EMAIL_CODE_SECRET':'x'*64,'RG_SMTP_HOST':'smtp.invalid','RG_SMTP_USER':'demo','RG_SMTP_PASSWORD':'test','RG_SMTP_FROM':'demo@example.org'}.items():
        monkeypatch.setenv(k,v)
    sent=[]
    monkeypatch.setattr(er,'send_code',lambda cfg,email,code:sent.append((email,code)))
    return sent

def test_email_registration_http(backend,mail):
    a=client(backend)
    d=dict(person('mailuser'),email='mail@example.org',password_confirmation=person('mailuser')['password'])
    assert a('/api/account/me')[1]['email_required'] is True
    assert a('/api/account/register',person('bypass'))[0]==400
    st,result,h=a('/api/account/register',d)
    assert st==202 and 'Set-Cookie' not in h
    assert len(mail)==1 and mail[0][0]==d['email']
    assert a('/api/account/login',d)[0]==401
    with accounts.connection() as db:
        row=db.execute('SELECT * FROM registration_challenges').fetchone()
        assert row['password_hash'].startswith('scrypt-v1:')
        assert row['code_hash']!=mail[0][1]
    code=mail[0][1]
    wrong='000000' if code!='000000' else '111111'
    assert a('/api/account/register/confirm',{'challenge':result['challenge'],'code':wrong})[0]==400
    assert a('/api/account/register/confirm',{'challenge':result['challenge'],'code':code})[0]==201
    assert a('/api/account/register/confirm',{'challenge':result['challenge'],'code':code})[0]==400
    assert a('/api/account/me')[1]['user']['login']=='mailuser'

def test_attempt_limit_and_cooldown(backend,mail):
    a=client(backend)
    d=dict(person('mailtwo'),email='two@example.org',password_confirmation=person('mailtwo')['password'])
    st,r,_=a('/api/account/register',d)
    assert st==202
    assert a('/api/account/register',d)[0]==429
    code=mail[0][1]
    for _ in range(5):
        assert a('/api/account/register/confirm',{'challenge':r['challenge'],'code':'000000' if code!='000000' else '111111'})[0]==400
    assert a('/api/account/register/confirm',{'challenge':r['challenge'],'code':code})[0]==400
    assert a('/api/account/me')[1]['user'] is None

def test_missing_smtp_fail_closed(backend,mail,monkeypatch):
    monkeypatch.delenv('RG_SMTP_PASSWORD')
    a=client(backend)
    assert a('/api/account/register',dict(person('missing'),email='test@example.org'))[0]==503
    assert a('/api/account/me')[1]['user'] is None

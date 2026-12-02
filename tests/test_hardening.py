import json
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import pytest
from ai_engine import agent_runtime as rt
from technical.engine import compose
from ai_engine.experiment import parse
from test_accounts import backend,client,person

@pytest.mark.parametrize('raw',['{"x":1e999}','{"x":'+ '['*45+'0'+']'*45+'}','{"x":1,"x":2}'])
def test_invalid_json(raw):
    with pytest.raises(ValueError):parse(raw)

def test_http_hardening(backend):
    a=client(backend)
    status,_,headers=a('/api/status')
    assert status==200 and headers['X-Frame-Options']=='DENY'
    assert 'microphone=()' in headers['Permissions-Policy'].split(', ')
    assert "frame-ancestors 'none'" in headers['Content-Security-Policy']
    assert a('/api/compose',{}, {'Content-Type':'application/json-malicious'})[0]==415
    for raw in [b'{"x":1e999}', b'{"x":1,"x":2}', b'{"x":'+b'['*1500+b'0'+b']'*1500+b'}']:
        req=Request(backend+'/api/compose',data=raw,headers={'Content-Type':'application/json'})
        with pytest.raises(HTTPError) as e:urlopen(req,timeout=5)
        assert e.value.code==400

def test_failed_step_is_atomic(monkeypatch):
    state={'candidate':None,'monitor':None,'failures':0,'steps':[],'error':None}
    row={'payload':json.dumps(state)}; saved={}
    monkeypatch.setattr(rt,'claim',lambda:row)
    def fail(s,*args):
        s['candidate']={'invalid':True};s['steps'].append({'tool':'bad'});raise ValueError('bad')
    monkeypatch.setattr(rt,'step',fail)
    monkeypatch.setattr(rt,'save',lambda row,s,status,*args:saved.update(state=s,status=status))
    assert rt.run_once()
    assert saved['state']['candidate'] is None and saved['state']['steps']==[]
    assert saved['state']['failures']==1 and saved['status']=='queued'

def test_monitor_rejects_stale_review():
    c=compose('delivery',10000,7)
    s={'candidate':c,'terms':{'kind':'delivery','amount':10000,'deadline':7},'monitor':{'due':0},'require_llm_review':True,'llm_review':{'decision':'ok','sha256':'stale'}}
    with pytest.raises(ValueError):rt.monitor(s)

def test_host_and_health(backend,monkeypatch):
    a=client(backend)
    assert a('/api/status',headers={'Host':'untrusted.test'})[0]==403
    assert a('/api/compose',{}, {'Sec-Fetch-Site':'cross-site'})[0]==403
    assert a('/api/health')[0]==503
    monkeypatch.setattr(rt,'stamp',lambda:100000)
    rt.heartbeat('test-worker')
    status,result,_=a('/api/health');assert status==200 and result['worker']=='active'
    monkeypatch.setattr(rt,'stamp',lambda:100000+rt.LEASE+1)
    assert a('/api/health')[0]==503

def test_db_error_is_json(backend,monkeypatch):
    from technical import accounts; import sqlite3
    def fail(*args):raise sqlite3.OperationalError('private database details')
    monkeypatch.setattr(accounts,'who',fail)
    status,result,_=client(backend)('/api/account/me')
    assert status==503 and 'private' not in result['error']

def test_rate_limiter_bounded(monkeypatch):
    from technical import http_hardening as h
    t=[10];monkeypatch.setattr(h.time,'monotonic',lambda:t[0])
    lim=h.RateLimit(2,60,capacity=2)
    assert lim.allow('a') and lim.allow('a') and not lim.allow('a')
    assert lim.allow('b');t[0]+=61;assert lim.allow('a');assert lim.allow('c');assert len(lim.entries)==2

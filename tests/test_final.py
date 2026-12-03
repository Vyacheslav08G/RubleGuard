import json
import pytest
from technical import accounts
from competition import evaluate,load_cases,properties,live
from technical.engine import compose,verify,CLASSES

@pytest.mark.parametrize('kind',CLASSES)
def test_independent_properties(kind):
 assert all(properties(compose(kind,1000,7)).values())

def test_benchmark():
 r=evaluate(load_cases('benchmarks/synthetic.json'))
 assert r['correct']==50 and r['property_checks']==300 and r['deadlocks_rejected']==3 and all(r['targets'].values())

def test_bad_rules():
 c=compose('service',1000,3); c['rules'][0]['actor']=[]
 assert not verify(c)['ok']

def test_rate_limit(tmp_path,monkeypatch):
 monkeypatch.setattr(accounts,'DB',tmp_path/'test.sqlite3');accounts.init()
 for i in range(8):
  with pytest.raises(accounts.AccountError) as e:accounts.authenticate('login',{'login':'none','password':'wrong-password-123'})
  assert e.value.status==401
 with pytest.raises(accounts.AccountError) as e:accounts.authenticate('login',{'login':'none','password':'wrong-password-123'})
 assert e.value.status==429

def test_live_no_key(monkeypatch):
 monkeypatch.delenv('GIGACHAT_CREDENTIALS',raising=False);monkeypatch.delenv('GIGACHAT_ACCESS_TOKEN',raising=False)
 with pytest.raises(RuntimeError):live(load_cases('benchmarks/synthetic.json'))

def test_amount_limit():
 with pytest.raises(ValueError):compose('service',10**16,7)

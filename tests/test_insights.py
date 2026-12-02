import pytest
from ai_engine.insights import compare_scenarios

def payload(**kw):
    return dict(amount=1500000,a={'kind':'delivery','deadline':7},b={'kind':'conditional','deadline':14},**kw)

def test_comparison():
    r=compare_scenarios(payload()); a,b=r['variants']; assert r['recommendation']=='authority'; assert a['verified'] and b['verified']; assert b['actor']=='oracle'
    for v in [a,b]:
        assert v['outcomes']['success']['state']=='paid'; assert v['outcomes']['timeout']['state']=='refunded'; assert v['outcomes']['wrong_actor']['state']=='locked'
        assert all(sum(x['balances'].values())==1500000 for x in v['outcomes'].values())

def test_rejected():
    p=payload();p['a']['trap']='deadlock';r=compare_scenarios(p); assert r['recommendation']=='b_only';assert not r['variants'][0]['outcomes']

def test_invalid():
    p=payload();p['b']['deadline']=0
    with pytest.raises(ValueError):compare_scenarios(p)

def test_offline(monkeypatch):
    monkeypatch.delenv('GIGACHAT_CREDENTIALS',raising=False);monkeypatch.delenv('GIGACHAT_ACCESS_TOKEN',raising=False)
    assert compare_scenarios(payload(ai=True,language='en'))['ai']['mode']=='offline'

def test_ai_failure_preserves_comparison(monkeypatch):
    from ai_engine import insights
    monkeypatch.setattr(insights,'configured',lambda:True)
    def fail(*args,**kw):raise OSError('offline')
    monkeypatch.setattr(insights,'chat',fail)
    r=compare_scenarios(payload(ai=True))
    assert r['ai']['mode']=='error' and r['variants'][0]['verified']

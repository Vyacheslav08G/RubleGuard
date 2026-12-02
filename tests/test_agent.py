import pytest
from ai_engine import agent

@pytest.mark.parametrize('trap',[None,'deadlock','unauthorized','double'])
def test_agent_repairs_and_verifies(trap):
    r=agent.run({'kind':'delivery','amount':15000000,'deadline':7,'trap':trap})
    assert r['status']=='ready' and r['after']['ok'] and r['requires_review']
    assert r['before']['ok'] == (trap is None)
    assert r['candidate']['amount']==15000000 and r['candidate']['deadline']==7
    assert not r['final_graph']['counterexamples']
    assert len(r['audit']['traces'])==5
    assert {t['final'] for t in r['audit']['traces']}=={'paid','refunded'}

def test_agent_offline_ai(monkeypatch):
    monkeypatch.setattr(agent.ai,'configured',lambda:False)
    assert agent.run({'source':'ai','intent':'test'})['status']=='needs_input'

def test_agent_recommend_offline(monkeypatch):
    monkeypatch.setattr(agent.ai,'configured',lambda:False)
    r=agent.run({'kind':'service','amount':100,'deadline':1,'recommend':True})
    assert r['recommendation']['mode']=='offline'

def test_agent_ai_uses_explicit_proposal(monkeypatch):
    from technical.engine import compose
    monkeypatch.setattr(agent.ai,'configured',lambda:True)
    monkeypatch.setattr(agent.ai,'generate',lambda intent:{'proposal':compose('deposit',170000,9)})
    r=agent.run({'source':'ai','intent':'залог'})
    assert r['mode']=='gigachat' and r['requires_review'] and r['candidate']['kind']=='deposit'

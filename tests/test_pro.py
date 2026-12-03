import pytest
from technical.engine import compose,CLASSES
from technical.audit import audit,repair
from ai_engine.ai import chat,generate
@pytest.mark.parametrize('kind',CLASSES)
def test_traces(kind):
    c=compose(kind,3000,5);a=audit(c);assert len(a['traces'])==6
    assert [t['final'] for t in a['traces']]==['paid','refunded','refunded','paid','refunded','refunded']
    for t in a['traces']:
        for s in t['steps']:assert sum(s['balances'].values())==3000
@pytest.mark.parametrize('trap',['deadlock','double','unauthorized'])
def test_repair(trap):
    r=repair(compose('delivery',3000,5,trap));assert not r['before']['verdict']['ok'];assert r['after']['verdict']['ok']
def test_offline(monkeypatch):
    for k in ('GIGACHAT_CREDENTIALS','GIGACHAT_ACCESS_TOKEN'):monkeypatch.delenv(k,raising=False)
    assert chat('test')['mode']=='offline'
    with pytest.raises(ValueError):generate('test')

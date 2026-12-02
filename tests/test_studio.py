import pytest
from technical.engine import compose,CLASSES
from technical.modelcheck import explore
from ai_engine.experiment import compare
@pytest.mark.parametrize('kind',CLASSES)
def test_graph_good(kind):
 r=explore(compose(kind,1000,7));assert r['states']>0 and not r['counterexamples']
@pytest.mark.parametrize('trap',['deadlock','double','unauthorized'])
def test_graph_bad(trap):
 r=explore(compose('delivery',1000,7,trap));assert r['counterexamples'] and not r['verdict']['ok']
def test_experiment_offline(monkeypatch):
 for k in ('GIGACHAT_CREDENTIALS','GIGACHAT_ACCESS_TOKEN'):monkeypatch.delenv(k,raising=False)
 assert not compare(compose('delivery',1000,7))['measured']

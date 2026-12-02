import pytest
from technical.engine import *
@pytest.mark.parametrize('kind',CLASSES)
def test_good(kind):
    c=compose(kind,10000,5); assert verify(c)['ok']; event,actor=CLASSES[kind]
    assert execute(c,'locked',event,actor,4)=='paid'
    assert execute(c,'locked',event,actor,5)=='locked'
    assert execute(c,'locked','timeout','clock',5)=='refunded'
    assert execute(c,'locked',event,'seller',1)=='locked'
    assert execute(c,'paid',event,actor,2)=='paid'
    for state in ['locked','paid','refunded']: assert sum(balances(c,state).values())==c['amount']
@pytest.mark.parametrize('kind',CLASSES)
@pytest.mark.parametrize('trap',['deadlock','unauthorized','double'])
def test_bad(kind,trap):
    c=compose(kind,10000,5,trap); assert not verify(c)['ok']
    with pytest.raises(ValueError): execute(c,'locked','timeout','clock',5)
def test_benchmark(): assert benchmark()['correct']==50

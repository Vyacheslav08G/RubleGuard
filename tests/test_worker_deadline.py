from ai_engine import agent_runtime as rt
from technical import platform_extra
from test_accounts import backend
from test_reliability25 import make, owner


def test_recovery_honors_delivery_received_before_deadline(backend, monkeypatch):
    """A worker outage must not turn a timely delivery into a timeout refund."""
    _, uid = owner(backend)
    task_id = make(uid)
    now = rt.stamp()
    monkeypatch.setattr(rt, "stamp", lambda: now)
    for _ in range(12):
        if not rt.run_once():
            break
    deadline = rt.approve(uid, task_id, 5)["due"]

    now = deadline - 1
    event_id = "confirmed-before-timeout"
    assert not rt.enqueue_event(uid, task_id, event_id)["duplicate"]
    # The first worker claims the event, then stops before saving its result.
    assert rt.claim(worker_id="first")["id"] == task_id
    now += rt.HEARTBEAT_TTL + 1
    assert now > deadline
    assert rt.run_once(worker_id="replacement")

    task = rt.listing(uid)[0]
    assert task["recoveries"] == 1
    assert task["status"] == "completed"
    assert task["monitor"]["state"] == "paid"
    assert task["monitor"]["balances"] == {"buyer": 0, "escrow": 0, "seller": 10000}
    assert rt.enqueue_event(uid, task_id, event_id)["duplicate"]
    assert not rt.run_once(worker_id="replacement")
    notices = [notice["title"] for notice in platform_extra.notifications(uid)]
    assert sum("виртуальная выплата выполнена" in title for title in notices) == 1

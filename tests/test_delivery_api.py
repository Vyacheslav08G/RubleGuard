from ai_engine import agent_runtime
from test_accounts import backend, client, person


def test_delivery_from_registration_to_payment(backend):
    """Exercise the HTTP flow used by the main site's manual delivery form."""
    request = client(backend)
    tasks = "/api/account/agent-tasks"
    status, registered, _ = request("/api/account/register", person("deliverydemo"))
    assert status == 201
    owner = {"owner_id": registered["user"]["id"]}

    interview = "/api/account/interview"
    terms = {"kind": "delivery", "amount": 12500, "deadline": 7}
    status, created, _ = request(interview + "/start", {**owner, "mode": "offline"})
    assert status == 201
    task_id = created["id"]

    def read_task():
        status, result, _ = request(tasks)
        assert status == 200
        return next(task for task in result["tasks"] if task["id"] == task_id)

    payload = {**owner, "id": task_id}
    status, _, _ = request(interview + "/message", {
        **payload, "revision": read_task()["revision"], "terms": terms,
    })
    assert status == 200
    status, _, _ = request(interview + "/confirm", {
        **payload, "revision": read_task()["revision"], "trap": None,
    })
    assert status == 200
    for _ in range(agent_runtime.MAX_STEPS):
        if not agent_runtime.run_once():
            break
    assert read_task()["status"] == "ready"
    status, _, _ = request(tasks + "/approve", {**payload, "seconds": 300})
    assert status == 200

    event = {**payload, "event_id": "confirm-" + task_id}
    status, accepted, _ = request(tasks + "/enqueue-event", event)
    assert status == 200
    assert accepted["state"] == "locked"
    assert agent_runtime.run_once()
    status, replay, _ = request(tasks + "/enqueue-event", event)
    assert status == 200
    assert replay["duplicate"] is True
    assert not agent_runtime.run_once()

    finished = read_task()
    assert finished["status"] == "completed"
    assert finished["monitor"]["state"] == "paid"
    assert finished["monitor"]["balances"] == {"escrow": 0, "buyer": 0, "seller": 12500}

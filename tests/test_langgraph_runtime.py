from copy import deepcopy

import pytest

from ai_engine import planner
from ai_engine.langgraph_agent import run_turn, build_graph


@pytest.mark.parametrize("tool", list(planner.TOOLS))
def test_routes_exactly_one_tool(tool):
    calls = []

    def execute(payload, name, call, started):
        calls.append(name)
        payload["steps"].append({"tool": name})
        return "queued"

    state = {"steps": []}
    assert run_turn(state, lambda s: tool, None, execute, 12) == "queued"
    assert calls == [tool]
    assert state["steps"] == [{"tool": tool}]


def test_limit_never_calls_model_or_tool():
    def forbidden(*args):
        pytest.fail("No call permitted at step limit")

    state = {"steps": [{}] * 12}
    assert run_turn(state, forbidden, forbidden, forbidden, 12) == "failed"


def test_invalid_tool_is_rejected():
    state = {"steps": []}
    with pytest.raises(planner.PlanError):
        run_turn(state, lambda s: "unknown", None, None, 12)


def test_failed_node_does_not_mutate_checkpoint():
    state = {"steps": [], "candidate": {"amount": 500}}
    original = deepcopy(state)

    def fail(payload, *args):
        payload["candidate"]["amount"] = 1
        raise ValueError("tool failure")

    with pytest.raises(ValueError):
        run_turn(state, lambda s: "critic", None, fail, 12)
    assert state == original


def test_graph_has_real_tool_nodes():
    graph = build_graph(planner.offline, None, None, 12)
    assert set(planner.TOOLS).issubset(graph.get_graph().nodes)

"""LangGraph routing for a single durable worker turn.

PostgreSQL agent_tasks remains the authoritative checkpoint. No independent
in-memory checkpoint or multi-tool replay is introduced.
"""
from copy import deepcopy
from functools import lru_cache
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ai_engine import planner


class TurnState(TypedDict, total=False):
    payload: dict
    tool: str
    status: str
    started: float


def build_graph(choose, call, execute, max_steps):
    def plan(state):
        payload = state["payload"]
        if len(payload["steps"]) >= max_steps:
            return {"status": "failed", "tool": "limit"}
        started = time.monotonic()
        tool = choose(deepcopy(payload))
        if tool not in planner.TOOLS:
            raise planner.PlanError("Неизвестный инструмент")
        return {"tool": tool, "started": started}

    def node_for(tool):
        def run(state):
            payload = deepcopy(state["payload"])
            status = execute(payload, tool, call, state["started"])
            return {"payload": payload, "status": status}
        return run

    graph = StateGraph(TurnState)
    graph.add_node("plan", plan)
    graph.add_edge(START, "plan")
    routes = {"limit": END}
    for tool in planner.TOOLS:
        graph.add_node(tool, node_for(tool))
        graph.add_edge(tool, END)
        routes[tool] = tool
    graph.add_conditional_edges("plan", lambda state: state["tool"], routes)
    return graph.compile()


@lru_cache(maxsize=8)
def cached_graph(choose, call, execute, max_steps):
    return build_graph(choose, call, execute, max_steps)


def run_turn(payload, choose, call, execute, max_steps):
    # Test doubles or custom callables need not be hashable.
    try:
        hash((choose, call, execute, max_steps))
    except TypeError:
        graph = build_graph(choose, call, execute, max_steps)
    else:
        graph = cached_graph(choose, call, execute, max_steps)
    result = graph.invoke({"payload": deepcopy(payload)})
    payload.update(result["payload"])
    return result["status"]

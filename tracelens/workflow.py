"""Optional LangGraph implementation. The scoped Desk owns conversation memory."""
from typing import TypedDict
from langgraph.graph import StateGraph, START, END

from .desk import decide, ROUTES


class State(TypedDict, total=False):
    q: str
    before: dict
    route: str
    result: dict


def compile_flow(desk):
    builder = StateGraph(State)
    builder.add_node("resolve", lambda state: {"route": decide(state["q"], desk.memory)})
    builder.add_edge(START, "resolve")

    def node(route):
        def invoke(state):
            return {"result": desk.execute(route, state["q"])}
        return invoke

    for route in ROUTES:
        builder.add_node(route, node(route))
        builder.add_edge(route, END)
    builder.add_conditional_edges("resolve", lambda state: state["route"], {r: r for r in ROUTES})
    return builder.compile()

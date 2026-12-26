"""Two instrumented LangGraph nodes, one tool and a local fake model. No API key is needed.

python -m pip install "PATH_TO_RUNPROOF[langgraph]"
python examples/langgraph_agent.py
"""

from __future__ import annotations

from typing import TypedDict

from runproof import RunProof, current_run
from runproof.adapters.langgraph import require_langgraph, traced_node

require_langgraph()

from langgraph.graph import END, START, StateGraph  # noqa: E402

ORDERS = {"A1": "delivered"}


class State(TypedDict, total=False):
    order_id: str
    status: str
    answer: str


@traced_node("retrieve")
def retrieve(state: State) -> State:
    with current_run().tool("lookup_order", read_only=True, operation_key=state["order_id"]):
        return {"status": ORDERS.get(state["order_id"], "not found")}


@traced_node("write")
def write(state: State) -> State:
    with current_run().model("fake-model") as call:
        answer = f"Order {state['order_id']} is {state['status']}"
        call.usage(input_tokens=12, output_tokens=len(answer.split()), source="synthetic")
    return {"answer": answer}


def build_graph():
    graph = StateGraph(State)
    graph.add_node("retrieve", retrieve)
    graph.add_node("write", write)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "write")
    graph.add_edge("write", END)
    return graph.compile()


def answer(client: RunProof, order_id: str) -> str:
    # One root run per invocation. LangGraph copies the context, so node spans attach to it.
    with client.run(name="support_graph", case_id="case-001", variant="baseline") as run:
        result = build_graph().invoke({"order_id": order_id})["answer"]
        run.evaluate(passed=result == "Order A1 is delivered")
    return result


if __name__ == "__main__":
    with RunProof(project="langgraph-example") as client:
        print(answer(client, "A1"))
    print("Next: runproof report --project langgraph-example")

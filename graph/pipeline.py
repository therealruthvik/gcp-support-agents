"""LangGraph pipeline: triage → specialist → (escalation)?"""
import uuid
from typing import Optional

import structlog
from langchain_core.messages import HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.checkpoint.memory import MemorySaver

from agents.escalation import escalation_node
from agents.specialists import (
    billing_node,
    general_node,
    route_after_specialist,
    technical_node,
)
from agents.triage import route_after_triage, triage_node
from graph.state import INITIAL_STATE, SupportState

log = structlog.get_logger()


def build_graph(checkpointer=None):
    builder = StateGraph(SupportState)

    builder.add_node("triage", triage_node)
    builder.add_node("billing", billing_node)
    builder.add_node("technical", technical_node)
    builder.add_node("general", general_node)
    builder.add_node("escalation", escalation_node)

    builder.add_edge(START, "triage")

    builder.add_conditional_edges(
        "triage",
        route_after_triage,
        {
            "billing": "billing",
            "technical": "technical",
            "general": "general",
            "escalation": "escalation",
        },
    )

    for specialist in ("billing", "technical", "general"):
        builder.add_conditional_edges(
            specialist,
            route_after_specialist,
            {"escalation": "escalation", "__end__": END},
        )

    builder.add_edge("escalation", END)

    cp = checkpointer or MemorySaver()
    return builder.compile(checkpointer=cp)


_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


async def run_support_pipeline(
    customer_message: str,
    customer_id: str,
    session_id: Optional[str] = None,
) -> dict:
    session_id = session_id or str(uuid.uuid4())
    graph = get_graph()

    initial = {
        **INITIAL_STATE,
        "session_id": session_id,
        "customer_id": customer_id,
        "messages": [HumanMessage(content=customer_message)],
    }

    config = {"configurable": {"thread_id": session_id}}
    result = await graph.ainvoke(initial, config=config)

    last_ai_msg = ""
    for msg in reversed(result["messages"]):
        if hasattr(msg, "type") and msg.type == "ai":
            content = msg.content
            if isinstance(content, list):
                content = " ".join(
                    b.get("text", "") if isinstance(b, dict) else str(b)
                    for b in content
                )
            last_ai_msg = content
            break

    log.info(
        "pipeline_complete",
        session_id=session_id,
        intent=result.get("intent"),
        escalated=result.get("escalated"),
    )

    return {
        "session_id": session_id,
        "response": last_ai_msg,
        "intent": result.get("intent"),
        "ticket_id": result.get("ticket_id"),
        "escalated": result.get("escalated", False),
    }


def stream_support_pipeline(
    customer_message: str,
    customer_id: str,
    session_id: Optional[str] = None,
):
    """Sync streaming generator for SSE / Streamlit."""
    session_id = session_id or str(uuid.uuid4())
    graph = get_graph()

    initial = {
        **INITIAL_STATE,
        "session_id": session_id,
        "customer_id": customer_id,
        "messages": [HumanMessage(content=customer_message)],
    }

    config = {"configurable": {"thread_id": session_id}}
    for event in graph.stream(initial, config=config, stream_mode="values"):
        msgs = event.get("messages", [])
        if msgs and hasattr(msgs[-1], "type") and msgs[-1].type == "ai":
            content = msgs[-1].content
            if isinstance(content, list):
                content = " ".join(
                    b.get("text", "") if isinstance(b, dict) else str(b)
                    for b in content
                )
            yield {
                "session_id": session_id,
                "delta": content,
                "intent": event.get("intent"),
                "ticket_id": event.get("ticket_id"),
                "escalated": event.get("escalated", False),
            }

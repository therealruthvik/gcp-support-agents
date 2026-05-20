"""Escalation agent: human handoff via Pub/Sub + ticket creation."""
import structlog
from langchain_core.messages import SystemMessage
from langgraph.prebuilt import create_react_agent

from agents.llm_factory import get_llm
from graph.state import SupportState
from tools.tools import ESCALATION_TOOLS

log = structlog.get_logger()

_SYSTEM = """You are an escalation agent. The customer's issue could not be resolved by automated agents.

Your job:
1. Apologize sincerely for the trouble
2. Call escalate_to_human with the customer_id, session_id, and a clear reason
3. Create a support ticket with full context
4. Give the customer the ticket number and expected response time

Be empathetic and professional. Do not promise specific outcomes."""


def escalation_node(state: SupportState) -> dict:
    llm = get_llm(temperature=0.2)
    react_agent = create_react_agent(llm, ESCALATION_TOOLS)

    result = react_agent.invoke({
        "messages": [
            SystemMessage(content=_SYSTEM),
            *state["messages"],
        ]
    })

    last_ai = result["messages"][-1]
    log.info("escalation_complete", session_id=state.get("session_id"))

    return {
        "messages": [last_ai],
        "escalated": True,
        "resolution": "escalated_to_human",
    }

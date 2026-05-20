"""Specialist agents (billing, technical, general) — ReAct pattern via create_react_agent."""
import structlog
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.prebuilt import create_react_agent

from agents.llm_factory import get_llm
from graph.state import SupportState
from rag.retriever import get_retriever
from tools.tools import BILLING_TOOLS, GENERAL_TOOLS, TECHNICAL_TOOLS
import config

log = structlog.get_logger()

_BILLING_SYSTEM = """You are a billing specialist for a SaaS company. Help customers with:
- Charges, invoices, refunds, subscription management
- Payment method issues
- Billing discrepancies

Use available tools to look up order/billing data. Always verify before promising refunds.
If the issue requires manager approval or legal review, say so explicitly."""

_TECHNICAL_SYSTEM = """You are a technical support specialist. Help customers with:
- API errors, integration issues, SDK bugs
- Service outages (check status first)
- Configuration problems, authentication failures

Use tools to search docs and check service status. Provide step-by-step troubleshooting.
Create a ticket for any issue needing engineering follow-up."""

_GENERAL_SYSTEM = """You are a general customer support specialist. Help customers with:
- Account questions, product features, onboarding
- How-to guides, best practices
- Feature requests and feedback

Search the knowledge base first before answering. Be concise and helpful."""


def _build_specialist_node(system_prompt: str, tools: list):
    llm = get_llm(temperature=0.1)
    react_agent = create_react_agent(llm, tools)

    def node(state: SupportState) -> dict:
        # Prepend RAG context if available
        docs = state.get("retrieved_docs", [])
        context_block = ""
        if docs:
            context_block = "\n\nRelevant knowledge base context:\n" + "\n---\n".join(docs[:3])

        augmented_system = system_prompt + context_block

        messages_with_system = [
            SystemMessage(content=augmented_system),
            *state["messages"],
        ]

        result = react_agent.invoke({
            "messages": messages_with_system,
        })

        last_ai = result["messages"][-1]
        iterations = state.get("agent_iterations", 0) + 1
        log.info("specialist_done", agent=system_prompt[:20], iterations=iterations)

        updates: dict = {
            "messages": [last_ai],
            "agent_iterations": iterations,
        }

        if iterations >= config.MAX_AGENT_ITERATIONS:
            updates["intent"] = "escalation"

        return updates

    return node


def billing_node(state: SupportState) -> dict:
    # Retrieve billing-specific docs before invoking agent
    retriever = get_retriever()
    query = _last_user_msg(state)
    docs = retriever.retrieve(f"billing refund payment {query}")
    state = {**state, "retrieved_docs": docs}
    return _build_specialist_node(_BILLING_SYSTEM, BILLING_TOOLS)(state)


def technical_node(state: SupportState) -> dict:
    retriever = get_retriever()
    query = _last_user_msg(state)
    docs = retriever.retrieve(f"technical error troubleshoot {query}")
    state = {**state, "retrieved_docs": docs}
    return _build_specialist_node(_TECHNICAL_SYSTEM, TECHNICAL_TOOLS)(state)


def general_node(state: SupportState) -> dict:
    retriever = get_retriever()
    query = _last_user_msg(state)
    docs = retriever.retrieve(query)
    state = {**state, "retrieved_docs": docs}
    return _build_specialist_node(_GENERAL_SYSTEM, GENERAL_TOOLS)(state)


def route_after_specialist(state: SupportState) -> str:
    if state.get("escalated") or state.get("intent") == "escalation":
        return "escalation"
    return "__end__"


def _last_user_msg(state: SupportState) -> str:
    for msg in reversed(state["messages"]):
        if hasattr(msg, "type") and msg.type == "human":
            return msg.content
    return ""

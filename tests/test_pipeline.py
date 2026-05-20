"""Integration tests for the LangGraph pipeline."""
import asyncio
import pytest
from unittest.mock import MagicMock, patch

from graph.state import SupportState


@pytest.mark.asyncio
async def test_triage_billing_intent():
    """Billing message → triage routes to billing node."""
    from agents.triage import triage_node
    from langchain_core.messages import HumanMessage

    state: SupportState = {
        "session_id": "test-1",
        "customer_id": "CUST-001",
        "messages": [HumanMessage(content="I was charged twice on my credit card last month")],
        "intent": "unknown",
        "confidence": 0.0,
        "retrieved_docs": [],
        "ticket_id": None,
        "order_id": None,
        "escalated": False,
        "resolution": None,
        "agent_iterations": 0,
        "metadata": {},
    }

    with patch("agents.triage.get_llm") as mock_llm:
        mock_response = MagicMock()
        mock_response.content = '{"intent": "billing", "confidence": 0.95, "summary": "Duplicate charge", "order_id": null, "urgency": "high"}'
        mock_llm.return_value.invoke.return_value = mock_response

        result = triage_node(state)

    assert result["intent"] == "billing"
    assert result["confidence"] == 0.95


@pytest.mark.asyncio
async def test_route_after_triage_escalation_on_low_confidence():
    from agents.triage import route_after_triage

    state = {"intent": "general", "confidence": 0.2}
    assert route_after_triage(state) == "escalation"


@pytest.mark.asyncio
async def test_route_after_triage_direct():
    from agents.triage import route_after_triage

    for intent in ("billing", "technical", "general"):
        state = {"intent": intent, "confidence": 0.9}
        assert route_after_triage(state) == intent


def test_tools_search_knowledge_base():
    """KB search returns strings."""
    from tools.tools import search_knowledge_base
    with patch("tools.tools._get_retriever") as mock:
        mock.return_value.retrieve.return_value = ["Refunds take 5-7 days."]
        result = search_knowledge_base.invoke({"query": "refund policy"})
    assert "Refund" in result or "refund" in result.lower()


def test_tools_lookup_order_found():
    from tools.tools import lookup_order
    result = lookup_order.invoke({"order_id": "ORD-001", "customer_id": "CUST-001"})
    assert "shipped" in result


def test_tools_lookup_order_not_found():
    from tools.tools import lookup_order
    result = lookup_order.invoke({"order_id": "ORD-999", "customer_id": "CUST-001"})
    assert "not found" in result

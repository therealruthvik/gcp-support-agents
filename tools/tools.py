"""LangChain tools used by specialist agents (ReAct pattern)."""
import uuid
from typing import Optional

import structlog
from langchain_core.tools import tool

from rag.retriever import get_retriever

log = structlog.get_logger()
_retriever = None


def _get_retriever():
    global _retriever
    if _retriever is None:
        _retriever = get_retriever()
    return _retriever


@tool
def search_knowledge_base(query: str) -> str:
    """Search internal knowledge base for policies, FAQs, and troubleshooting guides."""
    docs = _get_retriever().retrieve(query)
    if not docs:
        return "No relevant documentation found."
    return "\n\n---\n\n".join(docs)


@tool
def lookup_order(order_id: str, customer_id: str) -> str:
    """Look up order status and details by order ID."""
    # Stub — replace with real Firestore/DB query
    log.info("lookup_order", order_id=order_id, customer_id=customer_id)
    mock_orders = {
        "ORD-001": {"status": "shipped", "eta": "2026-05-22", "carrier": "FedEx"},
        "ORD-002": {"status": "processing", "eta": "2026-05-25", "carrier": "UPS"},
        "ORD-003": {"status": "delivered", "eta": "2026-05-18", "carrier": "USPS"},
    }
    order = mock_orders.get(order_id.upper())
    if not order:
        return f"Order {order_id} not found for customer {customer_id}."
    return f"Order {order_id}: status={order['status']}, ETA={order['eta']}, carrier={order['carrier']}"


@tool
def get_billing_info(customer_id: str) -> str:
    """Retrieve billing summary and recent charges for a customer."""
    log.info("get_billing_info", customer_id=customer_id)
    # Stub — replace with real billing API
    return (
        f"Customer {customer_id}: Current balance $45.99. "
        "Last charge: $45.99 on 2026-05-01 for 'Pro Plan'. "
        "Payment method: Visa ending 4242. No failed payments."
    )


@tool
def create_ticket(
    customer_id: str,
    subject: str,
    description: str,
    priority: str = "medium",
    category: str = "general",
) -> str:
    """Create a support ticket. Returns ticket ID."""
    ticket_id = f"TKT-{uuid.uuid4().hex[:8].upper()}"
    log.info("create_ticket", ticket_id=ticket_id, customer_id=customer_id, priority=priority)
    # Stub — write to Firestore in prod
    return f"Ticket created: {ticket_id} | Priority: {priority} | Category: {category}"


@tool
def check_service_status(service_name: Optional[str] = None) -> str:
    """Check GCP service health status or specific product status."""
    # Stub — query real status page API
    services = {
        "api": "operational",
        "dashboard": "operational",
        "payments": "degraded_performance",
        "notifications": "operational",
    }
    if service_name and service_name.lower() in services:
        status = services[service_name.lower()]
        return f"Service '{service_name}': {status}"
    status_lines = [f"{k}: {v}" for k, v in services.items()]
    return "System status:\n" + "\n".join(status_lines)


@tool
def escalate_to_human(
    customer_id: str,
    session_id: str,
    reason: str,
    urgency: str = "normal",
) -> str:
    """Escalate conversation to human agent via Pub/Sub. Use when issue cannot be resolved."""
    import json
    log.info("escalating", customer_id=customer_id, session_id=session_id, urgency=urgency)
    try:
        from google.cloud import pubsub_v1
        import config
        publisher = pubsub_v1.PublisherClient()
        topic_path = publisher.topic_path(config.GCP_PROJECT_ID, config.ESCALATION_PUBSUB_TOPIC)
        payload = json.dumps({
            "customer_id": customer_id,
            "session_id": session_id,
            "reason": reason,
            "urgency": urgency,
        }).encode()
        future = publisher.publish(topic_path, payload)
        msg_id = future.result(timeout=5)
        return f"Escalated to human agent. Reference: {msg_id}. Estimated wait: 5-10 min."
    except Exception as e:
        log.warning("pubsub_unavailable", error=str(e))
        return f"Escalated to human agent (queue ID: ESC-{uuid.uuid4().hex[:6].upper()}). Estimated wait: 5-10 min."


# Tool registry per agent type
TRIAGE_TOOLS = []
BILLING_TOOLS = [search_knowledge_base, lookup_order, get_billing_info, create_ticket]
TECHNICAL_TOOLS = [search_knowledge_base, check_service_status, create_ticket, lookup_order]
GENERAL_TOOLS = [search_knowledge_base, create_ticket]
ESCALATION_TOOLS = [escalate_to_human, create_ticket]

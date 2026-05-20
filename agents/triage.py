"""Triage agent: classify customer intent → route to specialist."""
import json
import structlog
from langchain_core.messages import HumanMessage, SystemMessage

from agents.llm_factory import get_llm
from graph.state import SupportState

log = structlog.get_logger()

SYSTEM_PROMPT = """You are a customer support triage agent. Classify the customer's issue.

Respond with JSON only:
{
  "intent": "<billing|technical|general|escalation>",
  "confidence": <0.0-1.0>,
  "summary": "<one-sentence summary of the issue>",
  "order_id": "<if mentioned, else null>",
  "urgency": "<low|medium|high>"
}

Intent definitions:
- billing: charges, invoices, refunds, payment methods, subscriptions
- technical: bugs, errors, outages, integration problems, API issues
- general: account, product questions, feature requests, onboarding
- escalation: angry customer, legal threats, critical data loss, safety issues
"""


def triage_node(state: SupportState) -> dict:
    llm = get_llm(temperature=0.0)
    last_msg = state["messages"][-1].content if state["messages"] else ""

    response = llm.invoke([
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=f"Customer message: {last_msg}"),
    ])

    raw = response.content
    if isinstance(raw, list):
        raw = " ".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in raw)
    # Strip markdown code fences if present
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("```", 2)[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        log.warning("triage_parse_error", raw=raw[:200])
        parsed = {"intent": "general", "confidence": 0.5, "summary": last_msg, "order_id": None}

    log.info("triage_result", intent=parsed.get("intent"), confidence=parsed.get("confidence"))

    updates: dict = {
        "intent": parsed.get("intent", "general"),
        "confidence": parsed.get("confidence", 0.5),
        "metadata": {
            **state.get("metadata", {}),
            "triage_summary": parsed.get("summary", ""),
            "urgency": parsed.get("urgency", "medium"),
        },
    }
    if parsed.get("order_id"):
        updates["order_id"] = parsed["order_id"]

    return updates


def route_after_triage(state: SupportState) -> str:
    intent = state.get("intent", "general")
    confidence = state.get("confidence", 0.0)

    if intent == "escalation" or confidence < 0.3:
        return "escalation"
    return intent  # billing | technical | general

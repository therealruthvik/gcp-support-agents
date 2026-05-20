from typing import Annotated, Any, Optional
from typing_extensions import TypedDict
from langgraph.graph.message import add_messages
from langchain_core.messages import BaseMessage


class SupportState(TypedDict):
    session_id: str
    customer_id: str
    messages: Annotated[list[BaseMessage], add_messages]
    intent: str                          # billing | technical | general | escalation
    confidence: float
    retrieved_docs: list[str]            # RAG context chunks
    ticket_id: Optional[str]
    order_id: Optional[str]
    escalated: bool
    resolution: Optional[str]
    agent_iterations: int
    metadata: dict[str, Any]


INITIAL_STATE: SupportState = {
    "session_id": "",
    "customer_id": "",
    "messages": [],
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

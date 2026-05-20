"""Streamlit customer-facing chat UI — streaming via SSE."""
import json
import os
import uuid

import httpx
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8080")

st.set_page_config(page_title="Support Chat", page_icon="💬", layout="centered")
st.title("Customer Support")
st.caption("Powered by multi-agent AI on GCP")

if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())
if "messages" not in st.session_state:
    st.session_state.messages = []
if "customer_id" not in st.session_state:
    st.session_state.customer_id = "CUST-DEMO"

with st.sidebar:
    st.header("Session")
    st.text(f"ID: {st.session_state.session_id[:8]}...")
    customer_id = st.text_input("Customer ID", value=st.session_state.customer_id)
    st.session_state.customer_id = customer_id
    if st.button("New Session"):
        st.session_state.session_id = str(uuid.uuid4())
        st.session_state.messages = []
        st.rerun()

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("meta"):
            meta = msg["meta"]
            cols = st.columns(3)
            cols[0].caption(f"Intent: `{meta.get('intent') or '-'}`")
            cols[1].caption(f"Ticket: `{meta.get('ticket_id') or '-'}`")
            cols[2].caption(f"Escalated: `{meta.get('escalated', False)}`")

INTENT_LABELS = {
    "billing": "💳 Billing",
    "technical": "🔧 Technical",
    "general": "💬 General",
    "escalation": "🚨 Escalation",
}

if prompt := st.chat_input("How can we help you today?"):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        status = st.status("Analyzing your request...", expanded=False)
        placeholder = st.empty()
        full_text = ""
        meta = {"intent": None, "ticket_id": None, "escalated": False}

        try:
            with httpx.Client(timeout=120.0) as client:
                with client.stream(
                    "POST",
                    f"{API_URL}/chat/stream",
                    json={
                        "message": prompt,
                        "customer_id": st.session_state.customer_id,
                        "session_id": st.session_state.session_id,
                    },
                ) as response:
                    response.raise_for_status()
                    for line in response.iter_lines():
                        if not line.startswith("data: "):
                            continue
                        payload = line[6:]
                        if payload == "[DONE]":
                            break
                        try:
                            event = json.loads(payload)
                        except json.JSONDecodeError:
                            continue

                        delta = event.get("delta", "")
                        if delta:
                            full_text = delta
                            intent = event.get("intent")
                            label = INTENT_LABELS.get(intent, "Processing")
                            status.update(label=f"{label} agent responding...")
                            placeholder.markdown(full_text + "▌")

                        meta = {
                            "intent": event.get("intent"),
                            "ticket_id": event.get("ticket_id"),
                            "escalated": event.get("escalated", False),
                        }

            placeholder.markdown(full_text)
            status.update(label="Done", state="complete", expanded=False)

            cols = st.columns(3)
            cols[0].caption(f"Intent: `{meta['intent'] or '-'}`")
            cols[1].caption(f"Ticket: `{meta['ticket_id'] or '-'}`")
            cols[2].caption(f"Escalated: `{meta['escalated']}`")

            st.session_state.messages.append({
                "role": "assistant",
                "content": full_text,
                "meta": meta,
            })

        except httpx.HTTPStatusError as e:
            status.update(label="Error", state="error")
            placeholder.error(f"API error: {e.response.status_code} — {e.response.text}")
        except httpx.ConnectError:
            status.update(label="Error", state="error")
            placeholder.error("Cannot connect to API. Is the backend running?")
        except Exception as e:
            status.update(label="Error", state="error")
            placeholder.error(f"Unexpected error: {e}")

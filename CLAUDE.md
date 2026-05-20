# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Dev Commands

```bash
# Install
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Pre-deploy checklist (run before every gcloud builds submit)
source .venv/bin/activate && python scripts/preflight.py

# Build FAISS index (run once after adding/changing docs in knowledge_base/docs/)
python3 -c "from rag.retriever import FaissRetriever; FaissRetriever().build_index()"

# Run API (dev, hot-reload)
uvicorn api.main:app --reload --port 8080

# Run Streamlit UI (expects API on :8080)
streamlit run ui/app.py

# Run tests
pip install pytest pytest-asyncio
pytest tests/ -v

# Run single test
pytest tests/test_pipeline.py::test_name -v
```

## Architecture

### LangGraph StateGraph (graph/pipeline.py)

`build_graph()` wires a `StateGraph(SupportState)` with five nodes:

```
START → triage → [billing | technical | general | escalation] → END
                          ↓ (if unresolved / iterations exceeded)
                      escalation → END
```

- `add_conditional_edges("triage", route_after_triage, {...})` dispatches to the four branches based on `state["intent"]` and `state["confidence"]`.
- Each specialist node (billing/technical/general) also has a conditional edge via `route_after_specialist` — if `state["escalated"]` is True or `state["intent"] == "escalation"` after the ReAct loop, execution routes to the escalation node.
- The graph is compiled with `MemorySaver` by default (in-memory per `thread_id`). `thread_id` = `session_id`, so conversation history persists within a session.
- `get_graph()` returns a module-level singleton. Pass `build_graph(checkpointer=...)` explicitly to swap the checkpointer.

### LLM Provider (agents/llm_factory.py)

`get_llm(temperature)` returns `ChatVertexAI` using `VERTEX_LLM_MODEL`, `GCP_PROJECT_ID`, `GCP_REGION`. Embeddings use `text-embedding-004` via Vertex AI. GCP Application Default Credentials required.

### RAG Dual-Mode (rag/retriever.py)

`get_retriever()` auto-selects the backend:
- `VECTOR_SEARCH_ENDPOINT_ID` is set → `VertexVectorSearchRetriever` (prod, Matching Engine)
- Empty → `FaissRetriever` (dev/local, `knowledge_base/faiss_index.pkl`)

`FaissRetriever` lazy-loads: on first `retrieve()` call it reads the pickle if present, otherwise calls `build_index()` which scans `knowledge_base/docs/**/*.txt`. Re-run `build_index()` whenever docs change.

Both classes satisfy the `Retriever` Protocol (`retrieve(query, k) -> list[str]`).

> **Prod stub:** `VertexVectorSearchRetriever._doc_store` is an empty dict — GCS document loading is not implemented. Neighbor IDs are returned but all map to empty strings until this is wired up.

### Tools Per Agent (tools/tools.py)

Tools are plain `@tool`-decorated functions. Four named lists act as the registry:

| List | Tools included |
|---|---|
| `BILLING_TOOLS` | search_knowledge_base, lookup_order, get_billing_info, create_ticket |
| `TECHNICAL_TOOLS` | search_knowledge_base, check_service_status, create_ticket, lookup_order |
| `GENERAL_TOOLS` | search_knowledge_base, create_ticket |
| `ESCALATION_TOOLS` | escalate_to_human, create_ticket |

`TRIAGE_TOOLS = []` — the triage node calls the LLM directly (no tool loop). Specialists use `create_react_agent(llm, tools)` from `langgraph.prebuilt`.

`escalate_to_human` publishes to the `ESCALATION_PUBSUB_TOPIC` Pub/Sub topic; it silently degrades if the GCP client is unavailable.

`lookup_order` and `get_billing_info` are stubs — replace with real Firestore/API calls.

### SupportState Fields (graph/state.py)

Key fields and which agents write them:

| Field | Writer | Notes |
|---|---|---|
| `intent` | triage_node, specialist nodes | `billing\|technical\|general\|escalation`; specialists set to `"escalation"` when `agent_iterations >= MAX_AGENT_ITERATIONS` |
| `confidence` | triage_node | < 0.3 forces escalation in `route_after_triage` |
| `retrieved_docs` | billing/technical/general nodes | Pre-fetched before the ReAct loop; top 3 injected into system prompt |
| `escalated` | escalation_node | Set to `True` on handoff |
| `agent_iterations` | specialist nodes | Incremented each ReAct call; cap = `config.MAX_AGENT_ITERATIONS` (5) |
| `messages` | all nodes | Annotated with `add_messages` (append-only) |
| `metadata` | triage_node | Stores `triage_summary` and `urgency` |

### API → Pipeline Flow (api/main.py)

`POST /chat` → `run_support_pipeline()` (async, `graph.ainvoke`) → returns full result.

`POST /chat/stream` → `stream_support_pipeline()` (sync generator, `graph.stream(stream_mode="values")`) wrapped in `run_in_executor` → SSE, one event per node that emits an AI message, terminated with `data: [DONE]`.

The Streamlit UI (`ui/app.py`) calls `POST /chat` synchronously via `httpx` and hardcodes `API_URL = "http://localhost:8080"`.

### Deploy / Infra

- `deploy/cloudbuild.yaml` — Cloud Build CI/CD: builds Docker image, pushes to Artifact Registry, deploys to Cloud Run.
- `deploy/terraform/` — Terraform for GCP resources: Cloud Run service, Pub/Sub topic, Vertex AI index endpoint, IAM bindings.
- Two Dockerfiles: `Dockerfile` (API) and `ui/Dockerfile` (Streamlit UI) — deployed as separate Cloud Run services.

## Key Extension Points

**Add a specialist agent:**
1. Add a system prompt and `_build_specialist_node(...)` call in `agents/specialists.py`.
2. Add `builder.add_node("myagent", my_node)` in `graph/pipeline.py`.
3. Wire it into `route_after_triage`'s destination dict and add its conditional edge to escalation.
4. Add the new intent label to `triage.py`'s system prompt.

**Add a tool:**
1. Decorate a function with `@tool` in `tools/tools.py`.
2. Append it to the appropriate `*_TOOLS` list(s).

**Swap the checkpointer (e.g., Firestore):**
Pass a `BaseCheckpointSaver` subclass to `build_graph(checkpointer=my_cp)`. Replace the `get_graph()` singleton initialisation in `graph/pipeline.py` if a new default is needed project-wide.

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `VERTEX_LLM_MODEL` | `gemini-1.5-pro-002` | Vertex AI model name |
| `GCP_PROJECT_ID` | — | Required for embeddings and Pub/Sub |
| `GCP_REGION` | `us-central1` | |
| `VECTOR_SEARCH_INDEX_ID` | — | Set to use Vertex AI Vector Search; empty = FAISS |
| `VECTOR_SEARCH_ENDPOINT_ID` | — | Set to use Vertex AI Vector Search; empty = FAISS |
| `ESCALATION_TOPIC` | `support-escalations` | Pub/Sub topic for human handoff |
| `MAX_AGENT_ITERATIONS` | `5` | ReAct loop cap before auto-escalation |

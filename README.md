# GCP Multi-Agent Customer Support System

LangGraph pipeline (triage → specialist → escalation) deployed on GCP via Cloud Run + Vertex AI. RAG over knowledge base, ReAct tool use, Firestore state, Streamlit UI.

## Architecture

```
Customer Message
      │
  [Triage Agent]          classify intent (billing/technical/general/escalation)
      │
  ┌───┴──────────────────────┐
  │          route           │
  ▼                          ▼
[Billing Agent]      [Technical Agent]     [General Agent]
 ReAct loop:          ReAct loop:           ReAct loop:
 - KB search          - KB search           - KB search
 - order lookup       - status check        - ticket create
 - billing info       - ticket create
 - ticket create
      │
  (if unresolved or angry)
      ▼
[Escalation Agent]   → Pub/Sub → human queue + ticket
```

## Stack

| Layer | Tech |
|---|---|
| Orchestration | LangGraph (StateGraph + MemorySaver) |
| LLM | Gemini via Vertex AI |
| RAG | FAISS (local) / Vertex AI Vector Search (prod) |
| Embeddings | Vertex AI `text-embedding-004` |
| State persistence | LangGraph MemorySaver → Firestore checkpointer |
| Escalation | Google Cloud Pub/Sub |
| API | FastAPI + uvicorn |
| UI | Streamlit |
| Deploy | Cloud Run + Cloud Build + Terraform |

---

## Local Setup

### 1. Prerequisites

- Python 3.11+
- GCP project with Application Default Credentials (`gcloud auth application-default login`)

### 2. Create virtualenv + install deps

```bash
cd gcp-support-agents
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

```env
GCP_PROJECT_ID=your-project
GCP_REGION=us-central1
VERTEX_LLM_MODEL=gemini-1.5-pro-002

# Leave blank to use local FAISS
VECTOR_SEARCH_INDEX_ID=
VECTOR_SEARCH_ENDPOINT_ID=
```

### 4. Add knowledge base docs

Drop `.txt` files into `knowledge_base/docs/`. Two sample files are already included:
- `billing_faq.txt`
- `technical_faq.txt`

### 5. Build FAISS index

```bash
python3 -c "
import sys; sys.path.insert(0, '.')
from rag.retriever import FaissRetriever
FaissRetriever().build_index()
print('Index built.')
"
```

### 6. Start API server

```bash
uvicorn api.main:app --reload --port 8080
```

Health check:
```bash
curl http://localhost:8080/health
# {"status":"ok"}
```

### 7. Send a test message

```bash
curl -X POST http://localhost:8080/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "I was charged twice on my credit card last month for order ORD-001",
    "customer_id": "CUST-001"
  }'
```

Expected response shape:
```json
{
  "session_id": "...",
  "response": "I can see your order ORD-001 was shipped...",
  "intent": "billing",
  "ticket_id": "TKT-XXXXXXXX",
  "escalated": false
}
```

### 8. Start Streamlit UI (optional)

In a second terminal:
```bash
source .venv/bin/activate
streamlit run ui/app.py
```

Open `http://localhost:8501`

---

## Run Tests

```bash
pip install pytest pytest-asyncio
pytest tests/ -v
```

---

## GCP Deployment

### Prerequisites

- GCP project with billing enabled
- APIs enabled: Cloud Run, Cloud Build, Artifact Registry, Firestore, Pub/Sub, Secret Manager, Vertex AI
- `gcloud` CLI authenticated: `gcloud auth login`

### 1. Provision infrastructure

```bash
cd deploy/terraform
terraform init
terraform apply -var project_id=YOUR_PROJECT_ID
```

### 2. Upload knowledge base to GCS

```bash
gsutil -m cp knowledge_base/docs/*.txt \
  gs://YOUR_PROJECT_ID-support-kb/docs/
```

### 3. Build + deploy via Cloud Build

```bash
gcloud builds submit \
  --config deploy/cloudbuild.yaml \
  --substitutions _REGION=us-central1 \
  --project YOUR_PROJECT_ID
```

Cloud Build will:
1. Build API + UI Docker images
2. Push to Artifact Registry
3. Deploy both services to Cloud Run

### 4. Get service URLs

```bash
gcloud run services describe support-agents-api \
  --region us-central1 --format "value(status.url)"
```

---

---

## Project Structure

```
gcp-support-agents/
├── agents/
│   ├── llm_factory.py      # LLM via Vertex AI (ChatVertexAI)
│   ├── triage.py           # Intent classification + routing
│   ├── specialists.py      # Billing / Technical / General ReAct agents
│   └── escalation.py       # Human handoff agent
├── graph/
│   ├── state.py            # LangGraph SupportState TypedDict
│   └── pipeline.py         # StateGraph wiring + run/stream helpers
├── rag/
│   └── retriever.py        # FAISS (dev) + Vertex AI Vector Search (prod)
├── tools/
│   └── tools.py            # LangChain tools: KB search, order lookup, ticket, escalate
├── api/
│   └── main.py             # FastAPI: POST /chat, POST /chat/stream, GET /health
├── ui/
│   └── app.py              # Streamlit chat UI
├── knowledge_base/
│   └── docs/               # Drop .txt knowledge base files here
├── deploy/
│   ├── cloudbuild.yaml     # Cloud Build CI/CD
│   └── terraform/          # GCP infra as code
├── tests/
│   └── test_pipeline.py
├── config.py
├── requirements.txt
└── Dockerfile
```

---

## Extending

**Add a new specialist agent:** add node in `agents/specialists.py`, register in `graph/pipeline.py` with `add_node` + `add_conditional_edges`.

**Add a new tool:** decorate with `@tool` in `tools/tools.py`, append to the relevant `*_TOOLS` list.

**Production state persistence:** swap `MemorySaver` in `graph/pipeline.py` for a Firestore checkpointer (LangGraph supports custom checkpointers via `BaseCheckpointSaver`).

**Vertex AI Vector Search:** set `VECTOR_SEARCH_INDEX_ID` + `VECTOR_SEARCH_ENDPOINT_ID` in `.env` — retriever auto-switches.

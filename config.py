import os
from dotenv import load_dotenv

load_dotenv()

# GCP
GCP_PROJECT_ID = os.getenv("GCP_PROJECT_ID", "your-gcp-project")
GCP_REGION = os.getenv("GCP_REGION", "us-central1")
GCP_BUCKET = os.getenv("GCP_BUCKET", f"{GCP_PROJECT_ID}-support-kb")

# Vertex AI Vector Search
VECTOR_SEARCH_INDEX_ID = os.getenv("VECTOR_SEARCH_INDEX_ID", "")
VECTOR_SEARCH_ENDPOINT_ID = os.getenv("VECTOR_SEARCH_ENDPOINT_ID", "")
EMBEDDING_MODEL = "text-embedding-004"

# LLM — Google Generative AI
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
VERTEX_LLM_MODEL = os.getenv("VERTEX_LLM_MODEL", "gemini-2.5-flash")

# Firestore
FIRESTORE_COLLECTION = "support_sessions"

# RAG
TOP_K_DOCS = 5
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200

# API
API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORT = int(os.getenv("API_PORT", "8080"))

# Escalation
ESCALATION_PUBSUB_TOPIC = os.getenv("ESCALATION_TOPIC", "support-escalations")
MAX_AGENT_ITERATIONS = 5

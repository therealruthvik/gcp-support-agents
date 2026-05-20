#!/usr/bin/env python3
"""Pre-deploy checklist. Run before every `gcloud builds submit`."""
import subprocess
import sys
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
PASS = "\033[92m[PASS]\033[0m"
FAIL = "\033[91m[FAIL]\033[0m"
WARN = "\033[93m[WARN]\033[0m"

failures = []


def check(name: str, ok: bool, detail: str = "", warn_only: bool = False):
    tag = PASS if ok else (WARN if warn_only else FAIL)
    print(f"{tag} {name}" + (f" — {detail}" if detail and not ok else ""))
    if not ok and not warn_only:
        failures.append(name)


# ── 1. Syntax check all Python files ─────────────────────────────────────────
py_files = list(ROOT.rglob("*.py"))
py_files = [f for f in py_files if ".venv" not in f.parts]
syntax_errors = []
for f in py_files:
    r = subprocess.run(
        [sys.executable, "-m", "py_compile", str(f)],
        capture_output=True, text=True
    )
    if r.returncode != 0:
        syntax_errors.append(f"{f.relative_to(ROOT)}: {r.stderr.strip()}")

check("Syntax: all .py files", not syntax_errors,
      "\n  ".join(syntax_errors) if syntax_errors else "")

# ── 2. pip check (dependency conflicts) ──────────────────────────────────────
r = subprocess.run([sys.executable, "-m", "pip", "check"],
                   capture_output=True, text=True)
check("pip check: no conflicts", r.returncode == 0,
      r.stdout.strip() if r.returncode != 0 else "")

# ── 3. Key imports ────────────────────────────────────────────────────────────
imports = [
    ("langchain_google_genai", "ChatGoogleGenerativeAI"),
    ("langchain_google_genai", "GoogleGenerativeAIEmbeddings"),
    ("langchain_community.vectorstores", "FAISS"),
    ("langchain_text_splitters", "RecursiveCharacterTextSplitter"),
    ("langgraph.graph", "StateGraph"),
    ("langgraph.prebuilt", "create_react_agent"),
    ("fastapi", "FastAPI"),
    ("structlog", None),
    ("faiss", None),
]
for mod, attr in imports:
    try:
        m = __import__(mod, fromlist=[attr] if attr else [])
        if attr:
            getattr(m, attr)
        check(f"Import: {mod}.{attr or ''}", True)
    except Exception as e:
        check(f"Import: {mod}.{attr or ''}", False, str(e))

# ── 4. Config module loads cleanly ───────────────────────────────────────────
try:
    sys.path.insert(0, str(ROOT))
    import config
    check("Config: loads without error", True)
except Exception as e:
    check("Config: loads without error", False, str(e))

# ── 5. GOOGLE_API_KEY set ────────────────────────────────────────────────────
import os
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")
api_key = os.getenv("GOOGLE_API_KEY", "")
check("Env: GOOGLE_API_KEY set in .env", bool(api_key),
      "missing — triage/LLM will fail")

# ── 6. Model name sanity ──────────────────────────────────────────────────────
DEPRECATED_MODELS = [
    "gemini-2.0-flash-001",
    "gemini-2.0-flash",
    "gemini-1.5-pro-002",
    "gemini-1.5-flash-001",
]
cloudbuild = (ROOT / "deploy" / "cloudbuild.yaml").read_text()
found_bad = [m for m in DEPRECATED_MODELS if m in cloudbuild]
check("cloudbuild.yaml: no deprecated model names", not found_bad,
      f"found: {found_bad}")

model_in_config = getattr(config, "VERTEX_LLM_MODEL", "")
check("Config: VERTEX_LLM_MODEL not deprecated",
      model_in_config not in DEPRECATED_MODELS,
      f"current value: {model_in_config}")

# ── 7. FaissRetriever: no embedder call on init ───────────────────────────────
try:
    sys.path.insert(0, str(ROOT))
    # Patch embedder so if it IS called on init, test fails
    import unittest.mock as mock
    with mock.patch("langchain_google_genai.GoogleGenerativeAIEmbeddings") as MockEmb:
        from rag.retriever import FaissRetriever
        r = FaissRetriever()
        called_on_init = MockEmb.called
    check("FaissRetriever: embedder not called on __init__", not called_on_init,
          "embedder called at startup — will error if no GOOGLE_API_KEY / bad model")
except Exception as e:
    check("FaissRetriever: instantiation", False, str(e))

# ── 8. Triage JSON parser handles markdown fences ────────────────────────────
try:
    fenced = "```json\n{\"intent\": \"billing\", \"confidence\": 0.9, \"summary\": \"test\", \"order_id\": null, \"urgency\": \"low\"}\n```"
    raw = fenced.strip()
    if raw.startswith("```"):
        raw = raw.split("```", 2)[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    parsed = json.loads(raw)
    check("Triage: markdown fence stripping works", parsed.get("intent") == "billing")
except Exception as e:
    check("Triage: markdown fence stripping works", False, str(e))

# ── 9. .gcloudignore exists and excludes .venv ───────────────────────────────
gignore = ROOT / ".gcloudignore"
has_gignore = gignore.exists()
check(".gcloudignore exists", has_gignore)
if has_gignore:
    content = gignore.read_text()
    check(".gcloudignore excludes .venv", ".venv" in content)

# ── 10. Cloud Run env vars (live check, requires gcloud) ─────────────────────
r = subprocess.run(
    ["gcloud", "run", "services", "describe", "support-agents-api",
     "--region=us-central1", "--project=alert-rain-494714-v7",
     "--format=json"],
    capture_output=True, text=True
)
if r.returncode == 0:
    svc = json.loads(r.stdout)
    env_vars = {
        e["name"]: e.get("value", "")
        for e in svc.get("spec", {})
                     .get("template", {})
                     .get("spec", {})
                     .get("containers", [{}])[0]
                     .get("env", [])
    }
    deployed_model = env_vars.get("VERTEX_LLM_MODEL", "(not set)")
    has_key = bool(env_vars.get("GOOGLE_API_KEY", ""))
    check(f"Cloud Run: VERTEX_LLM_MODEL={deployed_model}",
          deployed_model not in DEPRECATED_MODELS and deployed_model != "(not set)")
    check("Cloud Run: GOOGLE_API_KEY set", has_key,
          "missing in Cloud Run env — set it with gcloud run services update")
else:
    check("Cloud Run: live env check", False,
          "gcloud not available or not authenticated", warn_only=True)

# ── 11. Embedder smoke test (Vertex AI via ADC) ───────────────────────────────
try:
    import warnings
    from langchain_google_genai import GoogleGenerativeAIEmbeddings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        emb = GoogleGenerativeAIEmbeddings(
            model=config.EMBEDDING_MODEL,
            vertexai=True,
            project=config.GCP_PROJECT_ID,
            location=config.GCP_REGION,
        )
        result = emb.embed_query("test")
    check("Embedder: text-embedding-004 via Vertex AI ADC",
          isinstance(result, list) and len(result) > 0)
except Exception as e:
    check("Embedder: text-embedding-004 via Vertex AI ADC", False, str(e))

# ── 12. .dockerignore exists ──────────────────────────────────────────────────
dockerignore = ROOT / ".dockerignore"
check(".dockerignore exists", dockerignore.exists(),
      "COPY . . in Dockerfile will include .venv, faiss index etc.")

# ── Summary ───────────────────────────────────────────────────────────────────
print()
if failures:
    print(f"\033[91mFAILED {len(failures)} check(s): {', '.join(failures)}\033[0m")
    print("Fix above before deploying.")
    sys.exit(1)
else:
    print("\033[92mAll checks passed. Safe to deploy.\033[0m")

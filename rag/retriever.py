"""RAG retriever: local FAISS for dev, Vertex AI Vector Search for prod."""
from pathlib import Path
from typing import Protocol

import structlog
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

import config

log = structlog.get_logger()


class Retriever(Protocol):
    def retrieve(self, query: str, k: int = config.TOP_K_DOCS) -> list[str]: ...


class FaissRetriever:
    """Dev/local: FAISS index built from knowledge_base/ files."""

    _INDEX_DIR = Path("knowledge_base/faiss_index")

    def __init__(self):
        self._index = None
        self._embedder = None  # lazy — only built when index needed

    def _get_embedder(self):
        if self._embedder is None:
            from langchain_google_genai import GoogleGenerativeAIEmbeddings
            # vertexai=True uses ADC (service account in Cloud Run, gcloud ADC locally)
            # avoids google-genai SDK v1beta issue with text-embedding-004
            self._embedder = GoogleGenerativeAIEmbeddings(
                model=config.EMBEDDING_MODEL,
                vertexai=True,
                project=config.GCP_PROJECT_ID,
                location=config.GCP_REGION,
            )
        return self._embedder

    def build_index(self, docs_dir: str = "knowledge_base/docs") -> None:
        from langchain_community.vectorstores import FAISS

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=config.CHUNK_SIZE,
            chunk_overlap=config.CHUNK_OVERLAP,
        )
        raw_docs: list[Document] = []
        for p in Path(docs_dir).glob("**/*.txt"):
            text = p.read_text()
            chunks = splitter.create_documents([text], metadatas=[{"source": str(p)}])
            raw_docs.extend(chunks)

        if not raw_docs:
            log.warning("faiss_no_docs", docs_dir=docs_dir)
            self._index = None
            return

        log.info("building_faiss_index", doc_count=len(raw_docs))
        self._index = FAISS.from_documents(raw_docs, self._get_embedder())
        self._INDEX_DIR.mkdir(parents=True, exist_ok=True)
        self._index.save_local(str(self._INDEX_DIR))

    def _load_or_build(self) -> None:
        if self._index:
            return
        if (self._INDEX_DIR / "index.faiss").exists():
            try:
                from langchain_community.vectorstores import FAISS
                self._index = FAISS.load_local(
                    str(self._INDEX_DIR),
                    self._get_embedder(),
                    allow_dangerous_deserialization=True,
                )
            except Exception:
                log.warning("faiss_load_failed_rebuilding")
                self.build_index()
        else:
            self.build_index()

    def retrieve(self, query: str, k: int = config.TOP_K_DOCS) -> list[str]:
        self._load_or_build()
        if self._index is None:
            return []
        results = self._index.similarity_search(query, k=k)
        return [d.page_content for d in results]


class VertexVectorSearchRetriever:
    """Prod: Vertex AI Vector Search (Matching Engine)."""

    def __init__(self):
        import vertexai
        from google.cloud import aiplatform
        vertexai.init(project=config.GCP_PROJECT_ID, location=config.GCP_REGION)
        self._endpoint = aiplatform.MatchingEngineIndexEndpoint(
            index_endpoint_name=config.VECTOR_SEARCH_ENDPOINT_ID
        )
        from langchain_google_vertexai import VertexAIEmbeddings
        self._embedder = VertexAIEmbeddings(model_name=config.EMBEDDING_MODEL)
        self._doc_store: dict[str, str] = {}  # id → text, loaded from GCS

    def _embed(self, text: str) -> list[float]:
        return self._embedder.embed_query(text)

    def retrieve(self, query: str, k: int = config.TOP_K_DOCS) -> list[str]:
        vector = self._embed(query)
        neighbors = self._endpoint.find_neighbors(
            deployed_index_id=config.VECTOR_SEARCH_INDEX_ID,
            queries=[vector],
            num_neighbors=k,
        )
        ids = [n.id for n in neighbors[0]]
        return [self._doc_store.get(id_, "") for id_ in ids]


def get_retriever() -> Retriever:
    if config.VECTOR_SEARCH_ENDPOINT_ID:
        return VertexVectorSearchRetriever()
    return FaissRetriever()

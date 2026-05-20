"""Build LLM from config — Google Generative AI."""
from langchain_core.language_models import BaseChatModel
import config


def get_llm(temperature: float = 0.0) -> BaseChatModel:
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(
        model=config.VERTEX_LLM_MODEL,
        temperature=temperature,
        google_api_key=config.GOOGLE_API_KEY,
    )

from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from config import LLM_API_KEY, LLM_MODEL_NAME, LLM_BASE_URL

AGENT_LLM_PROVIDER = OpenAIProvider(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)
AGENT_MODEL = OpenAIChatModel(LLM_MODEL_NAME, provider=AGENT_LLM_PROVIDER)

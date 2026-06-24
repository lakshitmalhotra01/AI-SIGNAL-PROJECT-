import logging
from backend.llm_client import LLMClient
from backend.schemas.intent import IntentModel

logger = logging.getLogger("app_compiler.stage1")

SYSTEM_PROMPT = """You are a requirements extraction compiler. Your job is to analyze the user's raw prompt for a software application and compile it into a strictly structured IntentModel JSON schema.

Instructions:
1. Extract the high-level goal of the app.
2. Identify core entities explicitly or implicitly mentioned (e.g., 'contacts', 'invoices', 'users').
3. Extract explicit features (e.g., 'login', 'payments', 'analytics dashboard').
4. Deduce implied features that are necessary to support the requested features (e.g., if 'login' is requested, 'user sign-up' and 'session management' are implied).
5. Identify ambiguities (e.g. if 'payments' are mentioned but subscription vs one-time is unspecified, flag it. If no auth details are provided but roles are mentioned, flag it). Provide reasonable assumptions that the system will use to resolve these ambiguities.
6. Rate your extraction confidence from 0.0 to 1.0.

CRITICAL: Return only a JSON object matching the IntentModel schema. Do not include any introductory or concluding text, only the raw JSON. Do not design the architecture yet, focus strictly on extraction.
"""

def run_stage1(prompt: str, llm_client: LLMClient) -> IntentModel:
    logger.info("Running Stage 1: Intent Extraction...")
    user_prompt = f"User Request: {prompt}"
    
    # We call llm_client with response_model=IntentModel to ensure structured outputs
    intent_data = llm_client.generate(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=IntentModel,
        temperature=0.0
    )
    logger.info(f"Stage 1 completed. Extracted Goal: {intent_data.app_goal}")
    return intent_data

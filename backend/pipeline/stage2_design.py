import logging
import json
from backend.llm_client import LLMClient
from backend.schemas.intent import IntentModel
from backend.schemas.architecture import ArchitectureModel

logger = logging.getLogger("app_compiler.stage2")

SYSTEM_PROMPT = """You are a software architect compiler. Your job is to translate an IntentModel (which contains extracted goals, entities, and features) into a concrete system design ArchitectureModel.

Instructions:
1. Define entities with their fields, types, and descriptions. Entity names must be PascalCase singular (e.g. UserProfile, Contact). Field types must be string, integer, float, boolean, or datetime.
2. Establish relationships between entities (one-to-one, one-to-many, many-to-many).
3. Define user roles (e.g., User, Admin, PremiumUser).
4. Specify step-by-step user flows for each role.

Ensure strict consistency:
- Relational from_entity/to_entity fields must match defined entities exactly.
- All entities must have primary identity attributes (typically 'id', type integer or string).
- Role-based workflows should cover the core CRUD operations.

CRITICAL: Return only a JSON object matching the ArchitectureModel schema. Do not include markdown or other text.
"""

def run_stage2(intent: IntentModel, llm_client: LLMClient) -> ArchitectureModel:
    logger.info("Running Stage 2: System Design...")
    user_prompt = f"Intent Data:\n{intent.model_dump_json(indent=2)}"
    
    arch_data = llm_client.generate(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=ArchitectureModel,
        temperature=0.0
    )
    logger.info(f"Stage 2 completed. Designed {len(arch_data.entities)} entities and {len(arch_data.roles)} roles.")
    return arch_data

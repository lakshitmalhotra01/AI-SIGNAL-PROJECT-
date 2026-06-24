import logging
from backend.llm_client import LLMClient
from backend.schemas.architecture import ArchitectureModel
from backend.schemas.db_schema import DBSchema
from backend.schemas.api_schema import APISchema
from backend.schemas.ui_schema import UISchema
from backend.schemas.auth_schema import AuthSchema

logger = logging.getLogger("app_compiler.stage3")

DB_SYSTEM_PROMPT = """You are a database design compiler. Your job is to translate a system ArchitectureModel into a strictly structured DBSchema (SQLite compatible).

Instructions:
1. Define SQLite tables for all entities in the ArchitectureModel. Ensure table names are plural snake_case (e.g. 'contacts', 'invoices').
2. Add columns with types: INTEGER, VARCHAR, TEXT, BOOLEAN, FLOAT, DATETIME.
3. Mark primary keys (usually an 'id' column of type INTEGER with autoincrement/default).
4. Define foreign key links based on relationship schemas (e.g. 'user_id' -> 'users.id').
5. Define relevant indexes, including unique constraints if necessary.

CRITICAL: Return only a JSON object matching the DBSchema. No conversational text.
"""

API_SYSTEM_PROMPT = """You are an API design compiler. Your job is to translate a system ArchitectureModel and its DBSchema into an APISchema.

Instructions:
1. Create RESTful CRUD endpoints for the DB tables (e.g., GET /api/contacts, POST /api/contacts, PUT /api/contacts/{id}, DELETE /api/contacts/{id}).
2. Detail request body fields and response fields matching DB column types.
3. List DB operations associated with each endpoint (e.g. SELECT on table 'contacts').
4. Specify which user roles (from the ArchitectureModel) have permission to call each endpoint.

CRITICAL: The endpoint paths, methods, request/response fields, and DB table/column associations must align with the provided DBSchema exactly.
Return only a JSON object matching the APISchema.
"""

UI_SYSTEM_PROMPT = """You are a frontend UI design compiler. Your job is to compile a UISchema based on the ArchitectureModel, DBSchema, and APISchema.

Instructions:
1. Create standard pages matching the user flows (e.g., Dashboard page at '/', Login page at '/login', List/Form pages).
2. For each page, specify layout ('dashboard', 'auth', or 'blank') and required roles.
3. Populate pages with components: table, form, stats_card, chart, button, etc.
4. Each table or form component MUST hook up to the correct `api_call` path and `api_method` from the APISchema.
5. In component `props`, define headers, fields, and labels matching the API response fields.

CRITICAL: UI components must map exactly to endpoint paths and methods in the APISchema.
Return only a JSON object matching the UISchema.
"""

AUTH_SYSTEM_PROMPT = """You are an authentication & authorization compiler. Your job is to compile an AuthSchema based on the ArchitectureModel, DBSchema, APISchema, and UISchema.

Instructions:
1. Define roles and map them to their fine-grained permissions (e.g. role 'Admin' has permissions 'read:contacts', 'write:contacts', 'view:analytics').
2. Define access control gated rules for specific frontend page routes and backend API paths, mapping them to the allowed roles.

CRITICAL: Return only a JSON object matching the AuthSchema.
"""

def generate_db_schema(arch: ArchitectureModel, llm_client: LLMClient) -> DBSchema:
    logger.info("Generating DBSchema...")
    user_prompt = f"Architecture Design:\n{arch.model_dump_json(indent=2)}"
    return llm_client.generate(DB_SYSTEM_PROMPT, user_prompt, DBSchema, temperature=0.0)

def generate_api_schema(arch: ArchitectureModel, db_schema: DBSchema, llm_client: LLMClient) -> APISchema:
    logger.info("Generating APISchema...")
    user_prompt = (
        f"Architecture Design:\n{arch.model_dump_json(indent=2)}\n\n"
        f"Database Schema:\n{db_schema.model_dump_json(indent=2)}"
    )
    return llm_client.generate(API_SYSTEM_PROMPT, user_prompt, APISchema, temperature=0.0)

def generate_ui_schema(arch: ArchitectureModel, db_schema: DBSchema, api_schema: APISchema, llm_client: LLMClient) -> UISchema:
    logger.info("Generating UISchema...")
    user_prompt = (
        f"Architecture Design:\n{arch.model_dump_json(indent=2)}\n\n"
        f"Database Schema:\n{db_schema.model_dump_json(indent=2)}\n\n"
        f"API Schema:\n{api_schema.model_dump_json(indent=2)}"
    )
    return llm_client.generate(UI_SYSTEM_PROMPT, user_prompt, UISchema, temperature=0.0)

def generate_auth_schema(arch: ArchitectureModel, db_schema: DBSchema, api_schema: APISchema, ui_schema: UISchema, llm_client: LLMClient) -> AuthSchema:
    logger.info("Generating AuthSchema...")
    user_prompt = (
        f"Architecture Design:\n{arch.model_dump_json(indent=2)}\n\n"
        f"API Schema:\n{api_schema.model_dump_json(indent=2)}\n\n"
        f"UI Schema:\n{ui_schema.model_dump_json(indent=2)}"
    )
    return llm_client.generate(AUTH_SYSTEM_PROMPT, user_prompt, AuthSchema, temperature=0.0)

def run_stage3(arch: ArchitectureModel, llm_client: LLMClient) -> tuple[DBSchema, APISchema, UISchema, AuthSchema]:
    logger.info("Running Stage 3: Multi-layer Schema Generation...")
    
    db_schema = generate_db_schema(arch, llm_client)
    api_schema = generate_api_schema(arch, db_schema, llm_client)
    ui_schema = generate_ui_schema(arch, db_schema, api_schema, llm_client)
    auth_schema = generate_auth_schema(arch, db_schema, api_schema, ui_schema, llm_client)
    
    logger.info("Stage 3 completed: UI, API, DB, and Auth schemas generated.")
    return db_schema, api_schema, ui_schema, auth_schema

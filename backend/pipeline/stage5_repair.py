import logging
import re
import json
from typing import List, Dict, Any, Tuple
from pydantic import BaseModel
from backend.llm_client import LLMClient
from backend.schemas.app_config import AppConfigModel
from backend.schemas.db_schema import TableSchema, DBSchema
from backend.schemas.api_schema import EndpointSchema, APISchema
from backend.schemas.ui_schema import PageSchema, UISchema
from backend.schemas.auth_schema import GatedRuleSchema, AuthSchema
from backend.pipeline.stage4_validate import ValidationError, validate_app_config

logger = logging.getLogger("app_compiler.stage5")

class RepairDiff(BaseModel):
    path: str
    before: Any
    after: Any
    reason: str

REPAIR_SYSTEM_PROMPT = """You are a validation repair compiler. Your job is to repair a specific broken fragment of an application schema that failed a validation check.

You will be given:
1. The broken fragment JSON.
2. The specific validation error message.
3. The surrounding context (e.g., available API endpoints, roles, database columns) that you MUST remain consistent with.

Instructions:
- Analyze the validation error and modify the fragment JSON so that it is correct and consistent.
- Do not change fields that are unrelated to the error.
- Return ONLY the corrected JSON object. Do not include markdown wraps (like ```json) or explanation text. The output must be valid JSON matching the schema of the fragment.
"""

def parse_error_path(path: str) -> Tuple[str, int]:
    # Match patterns like: ui.pages[0], api.endpoints[1], db.tables[2], auth.gated_rules[0]
    match = re.match(r"(db|api|ui|auth)\.(tables|endpoints|pages|gated_rules)\[(\d+)\]", path)
    if match:
        section = match.group(1)  # db, api, ui, auth
        index = int(match.group(3))
        return section, index
    return "", -1

def repair_db_table(table: TableSchema, error: ValidationError, config: AppConfigModel, llm_client: LLMClient) -> TableSchema:
    logger.info(f"Repairing DB table: '{table.name}' due to error: {error.message}")
    context = {
        "existing_tables": [t.name for t in config.db.tables if t.name != table.name]
    }
    user_prompt = (
        f"Broken DB Table Fragment:\n{table.model_dump_json(indent=2)}\n\n"
        f"Validation Error:\n{error.message}\n\n"
        f"Context:\n{json.dumps(context, indent=2)}\n\n"
        "Please fix the table fragment and return the corrected JSON matching TableSchema."
    )
    return llm_client.generate(REPAIR_SYSTEM_PROMPT, user_prompt, TableSchema, temperature=0.0)

def repair_api_endpoint(endpoint: EndpointSchema, error: ValidationError, config: AppConfigModel, llm_client: LLMClient) -> EndpointSchema:
    logger.info(f"Repairing API endpoint: '{endpoint.method} {endpoint.path}' due to error: {error.message}")
    context = {
        "db_schema": config.db.model_dump(),
        "roles": [r.name for r in config.auth.roles]
    }
    user_prompt = (
        f"Broken API Endpoint Fragment:\n{endpoint.model_dump_json(indent=2)}\n\n"
        f"Validation Error:\n{error.message}\n\n"
        f"Context:\n{json.dumps(context, indent=2)}\n\n"
        "Please fix the endpoint fragment and return the corrected JSON matching EndpointSchema."
    )
    return llm_client.generate(REPAIR_SYSTEM_PROMPT, user_prompt, EndpointSchema, temperature=0.0)

def repair_ui_page(page: PageSchema, error: ValidationError, config: AppConfigModel, llm_client: LLMClient) -> PageSchema:
    logger.info(f"Repairing UI page: '{page.name}' due to error: {error.message}")
    context = {
        "api_endpoints": [{"path": e.path, "method": e.method} for e in config.api.endpoints],
        "roles": [r.name for r in config.auth.roles]
    }
    user_prompt = (
        f"Broken UI Page Fragment:\n{page.model_dump_json(indent=2)}\n\n"
        f"Validation Error:\n{error.message}\n\n"
        f"Context:\n{json.dumps(context, indent=2)}\n\n"
        "Please fix the UI page fragment and return the corrected JSON matching PageSchema."
    )
    return llm_client.generate(REPAIR_SYSTEM_PROMPT, user_prompt, PageSchema, temperature=0.0)

def repair_auth_rule(rule: GatedRuleSchema, error: ValidationError, config: AppConfigModel, llm_client: LLMClient) -> GatedRuleSchema:
    logger.info(f"Repairing Auth gated rule due to error: {error.message}")
    context = {
        "roles": [r.name for r in config.auth.roles],
        "ui_routes": [p.route for p in config.ui.pages],
        "api_paths": [e.path for e in config.api.endpoints]
    }
    user_prompt = (
        f"Broken Gated Rule Fragment:\n{rule.model_dump_json(indent=2)}\n\n"
        f"Validation Error:\n{error.message}\n\n"
        f"Context:\n{json.dumps(context, indent=2)}\n\n"
        "Please fix the gated rule fragment and return the corrected JSON matching GatedRuleSchema."
    )
    return llm_client.generate(REPAIR_SYSTEM_PROMPT, user_prompt, GatedRuleSchema, temperature=0.0)

def run_stage5(config: AppConfigModel, errors: List[ValidationError], llm_client: LLMClient, max_attempts_per_fragment: int = 2) -> Tuple[AppConfigModel, List[RepairDiff]]:
    logger.info(f"Running Stage 5 targeted repairs on {len(errors)} errors...")
    
    repair_diffs: List[RepairDiff] = []
    
    # We copy the config to avoid direct mutation during repair
    repaired_config = AppConfigModel.model_validate(config.model_dump())
    
    # Track repair attempts per unique path to prevent infinite loops
    repair_attempts: Dict[str, int] = {}
    
    for err in errors:
        section, index = parse_error_path(err.path)
        if index == -1:
            logger.warning(f"Could not parse index for path: {err.path}. Skipping targeted repair.")
            continue
            
        path_key = f"{section}.{index}"
        attempts = repair_attempts.get(path_key, 0)
        if attempts >= max_attempts_per_fragment:
            logger.warning(f"Max repair attempts ({max_attempts_per_fragment}) reached for {path_key}. Skipping.")
            continue
            
        repair_attempts[path_key] = attempts + 1
        
        try:
            if section == "db" and index < len(repaired_config.db.tables):
                before = repaired_config.db.tables[index].model_dump()
                fixed_table = repair_db_table(repaired_config.db.tables[index], err, repaired_config, llm_client)
                repaired_config.db.tables[index] = fixed_table
                repair_diffs.append(RepairDiff(
                    path=err.path,
                    before=before,
                    after=fixed_table.model_dump(),
                    reason=err.message
                ))
                
            elif section == "api" and index < len(repaired_config.api.endpoints):
                before = repaired_config.api.endpoints[index].model_dump()
                fixed_endpoint = repair_api_endpoint(repaired_config.api.endpoints[index], err, repaired_config, llm_client)
                repaired_config.api.endpoints[index] = fixed_endpoint
                repair_diffs.append(RepairDiff(
                    path=err.path,
                    before=before,
                    after=fixed_endpoint.model_dump(),
                    reason=err.message
                ))
                
            elif section == "ui" and index < len(repaired_config.ui.pages):
                before = repaired_config.ui.pages[index].model_dump()
                fixed_page = repair_ui_page(repaired_config.ui.pages[index], err, repaired_config, llm_client)
                repaired_config.ui.pages[index] = fixed_page
                repair_diffs.append(RepairDiff(
                    path=err.path,
                    before=before,
                    after=fixed_page.model_dump(),
                    reason=err.message
                ))
                
            elif section == "auth" and index < len(repaired_config.auth.gated_rules):
                before = repaired_config.auth.gated_rules[index].model_dump()
                fixed_rule = repair_auth_rule(repaired_config.auth.gated_rules[index], err, repaired_config, llm_client)
                repaired_config.auth.gated_rules[index] = fixed_rule
                repair_diffs.append(RepairDiff(
                    path=err.path,
                    before=before,
                    after=fixed_rule.model_dump(),
                    reason=err.message
                ))
                
        except Exception as repair_err:
            logger.error(f"Failed to repair fragment {err.path}: {repair_err}")
            
    return repaired_config, repair_diffs

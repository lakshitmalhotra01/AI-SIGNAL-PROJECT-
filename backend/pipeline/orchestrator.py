import time
import logging
from typing import List, Dict, Any, Tuple
from pydantic import BaseModel, Field

from backend.llm_client import LLMClient
from backend.schemas.intent import IntentModel
from backend.schemas.architecture import ArchitectureModel
from backend.schemas.app_config import AppConfigModel
from backend.schemas.db_schema import DBSchema
from backend.schemas.api_schema import APISchema
from backend.schemas.ui_schema import UISchema
from backend.schemas.auth_schema import AuthSchema

from backend.pipeline.stage1_intent import run_stage1
from backend.pipeline.stage2_design import run_stage2
from backend.pipeline.stage3_schema_gen import run_stage3
from backend.pipeline.stage4_validate import validate_app_config, ValidationReport, ValidationError
from backend.pipeline.stage5_repair import run_stage5, RepairDiff

logger = logging.getLogger("app_compiler.orchestrator")

class StageMetrics(BaseModel):
    stage_name: str
    latency_seconds: float
    status: str
    error_message: str | None = None

class PipelineExecutionResult(BaseModel):
    app_name: str
    success: bool
    config: AppConfigModel | None = None
    validation_report: ValidationReport | None = None
    repair_history: List[RepairDiff] = Field(default_factory=list)
    stage_metrics: List[StageMetrics] = Field(default_factory=list)
    total_latency: float = 0.0
    repair_loops_run: int = 0

def run_pipeline(app_name: str, prompt: str, llm_client: LLMClient, max_repair_loops: int = 3) -> PipelineExecutionResult:
    start_total = time.time()
    metrics: List[StageMetrics] = []
    repair_history: List[RepairDiff] = []
    
    intent = None
    arch = None
    db_schema = None
    api_schema = None
    ui_schema = None
    auth_schema = None
    
    # Stage 1: Intent Extraction
    s1_start = time.time()
    try:
        intent = run_stage1(prompt, llm_client)
        metrics.append(StageMetrics(stage_name="Stage 1: Intent Extraction", latency_seconds=time.time() - s1_start, status="success"))
    except Exception as e:
        logger.error(f"Stage 1 failed: {e}")
        metrics.append(StageMetrics(stage_name="Stage 1: Intent Extraction", latency_seconds=time.time() - s1_start, status="failed", error_message=str(e)))
        return PipelineExecutionResult(app_name=app_name, success=False, stage_metrics=metrics, total_latency=time.time() - start_total)
        
    # Stage 2: System Design Layer
    s2_start = time.time()
    try:
        arch = run_stage2(intent, llm_client)
        metrics.append(StageMetrics(stage_name="Stage 2: System Design", latency_seconds=time.time() - s2_start, status="success"))
    except Exception as e:
        logger.error(f"Stage 2 failed: {e}")
        metrics.append(StageMetrics(stage_name="Stage 2: System Design", latency_seconds=time.time() - s2_start, status="failed", error_message=str(e)))
        return PipelineExecutionResult(app_name=app_name, success=False, stage_metrics=metrics, total_latency=time.time() - start_total)
        
    # Stage 3: Schema Generation
    s3_start = time.time()
    try:
        db_schema, api_schema, ui_schema, auth_schema = run_stage3(arch, llm_client)
        metrics.append(StageMetrics(stage_name="Stage 3: Schema Gen", latency_seconds=time.time() - s3_start, status="success"))
    except Exception as e:
        logger.error(f"Stage 3 failed: {e}")
        metrics.append(StageMetrics(stage_name="Stage 3: Schema Gen", latency_seconds=time.time() - s3_start, status="failed", error_message=str(e)))
        return PipelineExecutionResult(app_name=app_name, success=False, stage_metrics=metrics, total_latency=time.time() - start_total)

    # Merge schemas
    app_config = AppConfigModel(
        app_name=app_name,
        intent=intent,
        architecture=arch,
        db=db_schema,
        api=api_schema,
        ui=ui_schema,
        auth=auth_schema
    )
    
    # Stage 4: Validation Engine & Stage 5: Repair Engine
    loops = 0
    validation_report = None
    s4_s5_start = time.time()
    
    while loops < max_repair_loops:
        validation_report = validate_app_config(app_config)
        if validation_report.is_valid:
            break
            
        logger.info(f"Pipeline invalid on loop {loops + 1}. Entering Stage 5 Repair Engine...")
        app_config, diffs = run_stage5(app_config, validation_report.errors, llm_client)
        repair_history.extend(diffs)
        loops += 1
        
    # Final Validation
    validation_report = validate_app_config(app_config)
    s4_s5_duration = time.time() - s4_s5_start
    metrics.append(StageMetrics(
        stage_name="Stages 4 & 5: Validate & Repair", 
        latency_seconds=s4_s5_duration, 
        status="success" if validation_report.is_valid else "warning"
    ))
    
    success = validation_report.is_valid
    total_duration = time.time() - start_total
    
    return PipelineExecutionResult(
        app_name=app_name,
        success=success,
        config=app_config,
        validation_report=validation_report,
        repair_history=repair_history,
        stage_metrics=metrics,
        total_latency=total_duration,
        repair_loops_run=loops
    )

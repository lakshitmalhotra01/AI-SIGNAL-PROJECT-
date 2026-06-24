import os
import time
import json
import sqlite3
import logging
from typing import List, Dict, Any, Optional

from backend.llm_client import LLMClient
from backend.eval.dataset import DATASET, EvalPrompt
from backend.pipeline.orchestrator import run_pipeline, PipelineExecutionResult

logger = logging.getLogger("app_compiler.eval_runner")

RESULTS_DIR = os.path.join(os.path.dirname(__file__), "results")
METRICS_JSON = os.path.join(RESULTS_DIR, "metrics.json")
EVAL_DB = "eval_results.db"

def init_eval_db():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    conn = sqlite3.connect(EVAL_DB)
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS eval_runs (
            run_id TEXT PRIMARY KEY,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            total_prompts INTEGER,
            success_count INTEGER,
            avg_latency REAL,
            total_cost REAL
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS eval_details (
            run_id TEXT,
            prompt_id TEXT,
            category TEXT,
            prompt TEXT,
            success BOOLEAN,
            latency REAL,
            repairs INTEGER,
            estimated_cost REAL,
            failure_message TEXT,
            FOREIGN KEY(run_id) REFERENCES eval_runs(run_id)
        )
        """
    )
    conn.commit()
    conn.close()

def estimate_token_cost(prompt: str, result: PipelineExecutionResult) -> float:
    # Approximate pricing for Gemini 1.5 Flash:
    # Input: $0.075 / 1M tokens ($0.000000075 per token)
    # Output: $0.30 / 1M tokens ($0.00000030 per token)
    # 1 token is roughly 4 characters
    input_tokens = len(prompt) / 4.0
    output_tokens = 0
    if result.config:
        output_tokens += len(result.config.model_dump_json()) / 4.0
        
    # Factor in repair loops
    for diff in result.repair_history:
        input_tokens += len(str(diff.before)) / 4.0
        output_tokens += len(str(diff.after)) / 4.0
        
    cost = (input_tokens * 0.000000075) + (output_tokens * 0.00000030)
    return round(cost, 6)

def run_eval_suite(llm_client: LLMClient) -> Dict[str, Any]:
    init_eval_db()
    run_id = f"eval_{int(time.time())}"
    logger.info(f"Starting Evaluation Run: {run_id}")
    
    details = []
    success_count = 0
    total_latency = 0.0
    total_cost = 0.0
    
    for item in DATASET:
        logger.info(f"Evaluating {item.id} ({item.category}): '{item.prompt[:40]}...'")
        
        # We limit the repair loops in fast mode or standard eval to keep things quick
        start_time = time.time()
        
        try:
            result = run_pipeline(
                app_name=f"App_{item.id.replace('-', '_')}",
                prompt=item.prompt,
                llm_client=llm_client,
                max_repair_loops=2
            )
            latency = time.time() - start_time
            success = result.success
            repairs = len(result.repair_history)
            cost = estimate_token_cost(item.prompt, result)
            fail_msg = None
            if not success and result.validation_report:
                fail_msg = "; ".join([e.message for e in result.validation_report.errors])
        except Exception as e:
            logger.error(f"Error compiling prompt {item.id}: {e}")
            latency = time.time() - start_time
            success = False
            repairs = 0
            cost = 0.0
            fail_msg = str(e)
            
        if success:
            success_count += 1
        total_latency += latency
        total_cost += cost
        
        details.append({
            "prompt_id": item.id,
            "category": item.category,
            "prompt": item.prompt,
            "success": success,
            "latency": round(latency, 2),
            "repairs": repairs,
            "estimated_cost": cost,
            "failure_message": fail_msg
        })
        
    avg_latency = total_latency / len(DATASET)
    
    # Save to SQLite
    conn = sqlite3.connect(EVAL_DB)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO eval_runs (run_id, total_prompts, success_count, avg_latency, total_cost) VALUES (?, ?, ?, ?, ?)",
        (run_id, len(DATASET), success_count, round(avg_latency, 2), round(total_cost, 4))
    )
    for d in details:
        cursor.execute(
            """
            INSERT INTO eval_details 
            (run_id, prompt_id, category, prompt, success, latency, repairs, estimated_cost, failure_message)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, d["prompt_id"], d["category"], d["prompt"], d["success"], d["latency"], d["repairs"], d["estimated_cost"], d["failure_message"])
        )
    conn.commit()
    conn.close()
    
    # Export metrics to JSON
    summary = {
        "run_id": run_id,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_prompts": len(DATASET),
        "success_count": success_count,
        "success_rate": round((success_count / len(DATASET)) * 100, 2),
        "avg_latency": round(avg_latency, 2),
        "total_cost": round(total_cost, 4),
        "details": details
    }
    
    with open(METRICS_JSON, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
        
    logger.info(f"Evaluation suite complete. Success Rate: {summary['success_rate']}%")
    return summary

def get_latest_results() -> Optional[Dict[str, Any]]:
    if os.path.exists(METRICS_JSON):
        try:
            with open(METRICS_JSON, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
    return None

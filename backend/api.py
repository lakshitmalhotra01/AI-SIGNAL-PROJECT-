import os
import time
import logging
from fastapi import FastAPI, HTTPException, Body
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

from backend.llm_client import LLMClient
from backend.pipeline.orchestrator import run_pipeline, PipelineExecutionResult
from backend.codegen.generator import generate_app
from backend.codegen.executor import start_app, stop_app, stop_all_apps, get_app_port, _active_processes
from backend.eval.runner import run_eval_suite, get_latest_results

load_dotenv()

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("app_compiler.api")

app = FastAPI(title="App Compiler Control API")

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize LLM client
llm_client = LLMClient()

class GenerateRequest(BaseModel):
    app_name: str
    prompt: str
    mode: str = "thorough"

@app.on_event("shutdown")
def shutdown_event():
    logger.info("Shutting down API server, stopping all running compiled apps...")
    stop_all_apps()

@app.get("/", response_class=HTMLResponse)
def get_dashboard():
    dashboard_path = os.path.join(os.path.dirname(__file__), "index.html")
    if os.path.exists(dashboard_path):
        with open(dashboard_path, "r", encoding="utf-8") as f:
            return f.read()
    raise HTTPException(status_code=404, detail="Dashboard index.html not found.")

@app.post("/api/generate")
def api_generate(payload: GenerateRequest):
    logger.info(f"Received compile request for app: {payload.app_name}")
    
    # 1. Generate run_id and prepare output directory
    run_id = f"{payload.app_name.lower()}_{int(time.time())}"
    output_dir = os.path.abspath(os.path.join("generated_apps", run_id))
    
    # Set repair loop depth based on mode
    max_loops = 3 if payload.mode == "thorough" else 1
    
    # 2. Run compile pipeline (Stages 1-5)
    result = run_pipeline(
        app_name=payload.app_name,
        prompt=payload.prompt,
        llm_client=llm_client,
        max_repair_loops=max_loops
    )
    
    if not result.success:
        # Return partial failure report
        return {
            "run_id": run_id,
            "success": False,
            "validation_report": result.validation_report.model_dump() if result.validation_report else None,
            "repair_history": [r.model_dump() for r in result.repair_history],
            "stage_metrics": [m.model_dump() for m in result.stage_metrics],
            "total_latency": round(result.total_latency, 2),
            "repair_loops_run": result.repair_loops_run
        }
        
    # 3. Code generation (Stage 6)
    try:
        generate_app(result.config, output_dir)
    except Exception as e:
        logger.error(f"Codegen failed: {e}")
        raise HTTPException(status_code=500, detail=f"Source code compilation error: {str(e)}")
        
    # 4. Start application process
    try:
        port = start_app(run_id, output_dir)
    except Exception as e:
        logger.error(f"Process startup failed: {e}")
        raise HTTPException(status_code=500, detail=f"Uvicorn startup error: {str(e)}")
        
    return {
        "run_id": run_id,
        "success": True,
        "port": port,
        "config": result.config.model_dump(),
        "validation_report": result.validation_report.model_dump(),
        "repair_history": [r.model_dump() for r in result.repair_history],
        "stage_metrics": [m.model_dump() for m in result.stage_metrics],
        "total_latency": round(result.total_latency, 2),
        "repair_loops_run": result.repair_loops_run
    }

@app.get("/api/apps/list")
def list_apps():
    """Lists running apps with run_ids and active ports."""
    running = []
    for rid, (proc, port) in _active_processes.items():
        if proc.poll() is None:
            running.append({"run_id": rid, "port": port})
    return running

@app.post("/api/apps/stop")
def stop_running_app(run_id: str):
    success = stop_app(run_id)
    if not success:
        raise HTTPException(status_code=404, detail="App process not running.")
    return {"success": True}

@app.post("/api/eval/run")
def run_evaluation():
    try:
        summary = run_eval_suite(llm_client)
        return summary
    except Exception as e:
        logger.error(f"Evaluation suite crash: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/eval/latest")
def get_latest_eval():
    results = get_latest_results()
    if not results:
        raise HTTPException(status_code=404, detail="No evaluation results found.")
    return results

if __name__ == "__main__":
    import uvicorn
    # Start on port 8000
    uvicorn.run("backend.api:app", host="127.0.0.1", port=8000, reload=True)

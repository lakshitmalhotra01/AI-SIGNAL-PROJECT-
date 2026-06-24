# App Compiler: Natural Language to Validated, Executable Software

This repository contains the **App Compiler**, a system built to behave like a software compiler for generating complete, production-grade applications:
```
Natural language requirements → Structured intent → Architecture design → UI/API/DB/Auth sub-schemas → Multi-layer validation → Targeted self-repair → Deterministic code generation → Live sandbox execution
```

---

## 🚀 Key Features

1. **Multi-Stage Generation Pipeline**: Separates prompt processing into isolated, sequential compilation stages (Intent Extraction, System Architecture design, independent Schema compilation) rather than hoping for a single-pass LLM result.
2. **Four-Layer Validation Engine**:
   - **Syntactic & Structural**: Asserts JSON parsing and Pydantic compliance.
   - **Referential**: Walks a cross-layer reference graph to check that UI elements call defined APIs, API operations read/write defined DB fields, and authorization paths have role bindings.
   - **Semantic**: Validates security access consistency (e.g. checking for role leakage or page-vs-endpoint gating mismatches).
3. **Targeted Self-Repair Engine**: If validation errors are encountered, the system isolates the specific schema slice, gathers relevant context, and prompt-patches only that slice. It limits repair sweeps and logs each change as a structural diff.
4. **Deterministic Code Generator & Sandbox**: Generates an integrated FastAPI + SQLAlchemy + SQLite backend and a React SPA index.html frontend. Starts the compiled app on a free local port dynamically.
5. **Developer Console & Evaluation Benchmark**: The dashboard serves as a real-time log, showing active compiler stages, collapsible schema code views, before/after repair diffs, nodes-edges dependency lists, an evaluation suite running 20 benchmark prompts, and an interactive iframe sandbox preview of compiled apps.

---

## 📁 Repository Structure

```
app-compiler/
├── backend/
│   ├── pipeline/
│   │   ├── stage1_intent.py        # NL -> structured IntentModel
│   │   ├── stage2_design.py        # Intent -> system ArchitectureModel
│   │   ├── stage3_schema_gen.py    # Architecture -> DB, API, UI, Auth sub-schemas
│   │   ├── stage4_validate.py      # Layered structural and referential validators
│   │   ├── stage5_repair.py        # Targeted repair engine
│   │   └── orchestrator.py         # End-to-end pipeline compiler runner
│   ├── schemas/                    # Pydantic schemas (contracts)
│   │   ├── intent.py
│   │   ├── architecture.py
│   │   ├── db_schema.py
│   │   ├── api_schema.py
│   │   ├── ui_schema.py
│   │   ├── auth_schema.py
│   │   └── app_config.py
│   ├── codegen/
│   │   ├── generator.py            # Compiles schemas to FastAPI code and React HTML
│   │   └── executor.py             # Subprocess runner managing active sandbox apps
│   ├── eval/
│   │   ├── dataset.py              # 10 real-world + 10 edge-case evaluation prompts
│   │   └── runner.py               # Computes success rates, latency, and costs
│   ├── tests/                      # Pytest validation and repair unit tests
│   ├── index.html                  # Developer Console frontend dashboard
│   ├── api.py                      # Main control server
│   ├── llm_client.py               # Caching client wrapper for Gemini & Anthropic
│   └── requirements.txt            # Python dependencies
├── generated_apps/                 # Sandbox folder containing compiled applications
└── README.md
```

---

## ⚙️ Setup & Execution

### 1. Configure API Keys
Add your API key to a local `.env` file or export it:
```env
GEMINI_API_KEY="your-gemini-api-key"
# OR
# ANTHROPIC_API_KEY="your-anthropic-api-key"
```
*Note: If no API keys are provided, the compiler automatically enters **Mock Fallback Mode**, generating functional mock applications and letting you fully test the dashboard and evaluation runner offline.*

### 2. Run Dashboard
Boot the compiler dashboard server:
```bash
python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Access Dashboard
Navigate to **[http://127.0.0.1:8000](http://127.0.0.1:8000)**:
- Input custom requirements or load benchmark presets.
- Run the 20-prompt evaluation benchmark.
- Swap role types (e.g. Admin, User) to interactively test access control rules inside the preview iframe.

### 4. Run Tests
Verify system integrity using pytest:
```bash
python -m pytest backend/tests/
```

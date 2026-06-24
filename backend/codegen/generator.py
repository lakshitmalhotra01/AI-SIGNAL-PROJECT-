import os
import re
import json
import logging
from backend.schemas.app_config import AppConfigModel

logger = logging.getLogger("app_compiler.generator")

def generate_app(config: AppConfigModel, output_dir: str) -> str:
    """
    Compiles the AppConfigModel into a fully executable FastAPI application.
    Returns the absolute path to the generated main file.
    """
    os.makedirs(output_dir, exist_ok=True)
    
    # 1. Generate FastAPI main.py
    main_py_content = _generate_backend_code(config)
    main_py_path = os.path.join(output_dir, "main.py")
    with open(main_py_path, "w", encoding="utf-8") as f:
        f.write(main_py_content)
        
    # 2. Generate UI static frontend (index.html)
    index_html_content = _generate_frontend_code(config)
    index_html_path = os.path.join(output_dir, "index.html")
    with open(index_html_path, "w", encoding="utf-8") as f:
        f.write(index_html_content)
        
    logger.info(f"Generated application '{config.app_name}' at {output_dir}")
    return main_py_path

def _generate_backend_code(config: AppConfigModel) -> str:
    # Build database tables model generation code
    model_defs = []
    pydantic_defs = []
    
    # Map column types to SQLAlchemy types
    type_map = {
        "INTEGER": "Integer",
        "VARCHAR": "String",
        "TEXT": "Text",
        "BOOLEAN": "Boolean",
        "FLOAT": "Float",
        "DATETIME": "DateTime"
    }
    
    pydantic_type_map = {
        "INTEGER": "int",
        "VARCHAR": "str",
        "TEXT": "str",
        "BOOLEAN": "bool",
        "FLOAT": "float",
        "DATETIME": "str"  # serialize datetime as string for simplified JSON transfer
    }

    # SQLAlchemy models imports
    model_defs.append("# SQLAlchemy Models")
    for table in config.db.tables:
        # PascalCase table name
        entity_name = "".join([part.capitalize() for part in table.name.split("_")])
        if entity_name.endswith("s"):
            entity_name = entity_name[:-1]  # Simple singularization
            
        model_def = f"class {entity_name}Model(Base):\n"
        model_def += f"    __tablename__ = '{table.name}'\n"
        
        for col in table.columns:
            sqa_type = type_map.get(col.type.upper(), "String")
            params = []
            if col.primary_key:
                params.append("primary_key=True")
                if col.type.upper() == "INTEGER":
                    params.append("autoincrement=True")
            if not col.nullable:
                params.append("nullable=False")
            if col.default:
                if col.default.upper() == "CURRENT_TIMESTAMP":
                    params.append("default=func.now()")
                else:
                    params.append(f"default={col.default}")
            if col.foreign_key:
                params.append(f"ForeignKey('{col.foreign_key}')")
                
            model_def += f"    {col.name} = Column({sqa_type}, {', '.join(params)})\n"
            
        model_defs.append(model_def)
        
        # Write Pydantic DTOs for each table
        fields_str = ""
        for col in table.columns:
            if col.primary_key:
                continue
            py_type = pydantic_type_map.get(col.type.upper(), "str")
            if col.nullable:
                fields_str += f"    {col.name}: Optional[{py_type}] = None\n"
            else:
                fields_str += f"    {col.name}: {py_type}\n"
                
        pydantic_defs.append(
            f"class {entity_name}Create(BaseModel):\n"
            f"{fields_str if fields_str else '    pass'}\n\n"
            f"class {entity_name}Response({entity_name}Create):\n"
            f"    id: int\n"
            f"    class Config:\n"
            f"        from_attributes = True\n"
        )
        
    model_code = "\n".join(model_defs)
    pydantic_code = "\n".join(pydantic_defs)
    
    # Compile route handlers based on APISchema
    routes = []
    for ep in config.api.endpoints:
        # Determine associated DB operation and table model
        db_op_code = ""
        op_imports = ""
        
        # Clean paths: FastAPI uses {id} syntax, APISchema should align
        route_path = ep.path
        
        # Determine parameter definition for function
        # e.g., if endpoint has path parameter {id}
        func_params = ["db: Session = Depends(get_db)", "x_user_role: str = Header(default='User')"]
        path_params = re.findall(r"\{([a-zA-Z0-9_]+)\}", route_path)
        for param in path_params:
            func_params.insert(0, f"{param}: int")  # Defaulting ID to integer
            
        # Access control decorator check
        auth_check = ""
        if ep.required_roles:
            auth_check = (
                f"    if x_user_role not in {ep.required_roles}:\n"
                f"        raise HTTPException(status_code=403, detail='Unauthorized role: ' + x_user_role)\n"
            )
            
        # Perform DB action
        if ep.db_operations:
            op = ep.db_operations[0]
            tname = op.table
            model_name = "".join([part.capitalize() for part in tname.split("_")])
            if model_name.endswith("s"):
                model_name = model_name[:-1]
            model_class = f"{model_name}Model"
            
            if op.operation == "select":
                if "id" in path_params:
                    db_op_code = (
                        f"    item = db.query({model_class}).filter({model_class}.id == id).first()\n"
                        f"    if not item:\n"
                        f"        raise HTTPException(status_code=404, detail='Item not found')\n"
                        f"    return item\n"
                    )
                else:
                    db_op_code = f"    return db.query({model_class}).all()\n"
                    
            elif op.operation == "insert":
                func_params.insert(0, f"payload: {model_name}Create")
                db_op_code = (
                    f"    db_item = {model_class}(**payload.model_dump())\n"
                    f"    db.add(db_item)\n"
                    f"    db.commit()\n"
                    f"    db.refresh(db_item)\n"
                    f"    return db_item\n"
                )
                
            elif op.operation == "update":
                func_params.insert(0, f"payload: {model_name}Create")
                db_op_code = (
                    f"    item = db.query({model_class}).filter({model_class}.id == id).first()\n"
                    f"    if not item:\n"
                    f"        raise HTTPException(status_code=404, detail='Item not found')\n"
                    f"    for k, v in payload.model_dump(exclude_unset=True).items():\n"
                    f"        setattr(item, k, v)\n"
                    f"    db.commit()\n"
                    f"    db.refresh(item)\n"
                    f"    return item\n"
                )
                
            elif op.operation == "delete":
                db_op_code = (
                    f"    item = db.query({model_class}).filter({model_class}.id == id).first()\n"
                    f"    if not item:\n"
                    f"        raise HTTPException(status_code=404, detail='Item not found')\n"
                    f"    db.delete(item)\n"
                    f"    db.commit()\n"
                    f"    return {{'success': True}}\n"
                )
        else:
            # Fallback mock success response
            db_op_code = "    return {'status': 'ok'}\n"
            
        route_method = ep.method.lower()
        func_name = f"{route_method}_{ep.path.replace('/', '_').replace('{', '').replace('}', '')}"
        
        routes.append(
            f"@app.{route_method}('{route_path}')\n"
            f"def {func_name}({', '.join(func_params)}):\n"
            f"{auth_check}"
            f"{db_op_code}"
        )
        
    routes_code = "\n\n".join(routes)
    
    # Combined FastAPI code template
    code = f"""import os
from typing import List, Optional
from fastapi import FastAPI, Depends, Header, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Text, Boolean, Float, DateTime, ForeignKey, func
from sqlalchemy.orm import declarative_base, sessionmaker, Session

# Setup SQLite Database
DATABASE_URL = "sqlite:///./app.db"
engine = create_engine(DATABASE_URL, connect_args={{"check_same_thread": False}})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# -----------------
# 1. MODELS DEFINED BY DBSCHEMA
# -----------------
{model_code}

Base.metadata.create_all(bind=engine)

# -----------------
# 2. PYDANTIC DTOS FOR APISCHEMA
# -----------------
{pydantic_code}

# -----------------
# 3. FASTAPI ROUTER SETUP
# -----------------
app = FastAPI(title="{config.app_name}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Serves React app index.html
@app.get("/")
def read_index():
    return FileResponse("index.html")

# Serves UI configuration for frontend renderer
@app.get("/api/ui_schema")
def get_ui_schema():
    return {{}}

# -----------------
# 4. COMPILED API ENDPOINTS
# -----------------
{routes_code}
"""
    return code

def _generate_frontend_code(config: AppConfigModel) -> str:
    template_path = os.path.join(os.path.dirname(__file__), "templates", "index_template.html")
    with open(template_path, "r", encoding="utf-8") as f:
        html = f.read()
    
    ui_dump = json.dumps(config.ui.model_dump(), indent=2)
    auth_dump = json.dumps(config.auth.model_dump(), indent=2)
    
    html = html.replace("{{APP_NAME}}", config.app_name)
    html = html.replace("{{UI_SCHEMA}}", ui_dump)
    html = html.replace("{{AUTH_SCHEMA}}", auth_dump)
    return html

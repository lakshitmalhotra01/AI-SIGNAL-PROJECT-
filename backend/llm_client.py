import os
import json
import sqlite3
import hashlib
import logging
from typing import Optional, Type, TypeVar, Any
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("app_compiler.llm")

T = TypeVar("T", bound=BaseModel)

class LLMClient:
    def __init__(self, db_path: str = "cache.db"):
        self.db_path = db_path
        self._init_cache_db()
        self.provider = "mock"
        
        # Check available API keys
        self.gemini_key = os.getenv("GEMINI_API_KEY")
        self.anthropic_key = os.getenv("ANTHROPIC_API_KEY")
        
        if self.anthropic_key:
            self.provider = "anthropic"
            import anthropic
            self.anthropic_client = anthropic.Anthropic(api_key=self.anthropic_key)
            logger.info("Using Anthropic LLM provider.")
        elif self.gemini_key:
            self.provider = "gemini"
            import google.generativeai as genai
            genai.configure(api_key=self.gemini_key)
            self.genai = genai
            logger.info("Using Gemini LLM provider.")
        else:
            self.provider = "mock"
            logger.warning("No API keys found in environment. LLMClient will operate in Mock Fallback Mode.")

    def _init_cache_db(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS prompt_cache (
                hash TEXT PRIMARY KEY,
                provider TEXT,
                prompt_data TEXT,
                response_text TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
        conn.close()

    def _get_cache(self, cache_hash: str) -> Optional[str]:
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT response_text FROM prompt_cache WHERE hash = ?", (cache_hash,))
            row = cursor.fetchone()
            conn.close()
            if row:
                logger.info(f"LLM Cache Hit for hash: {cache_hash}")
                return row[0]
        except Exception as e:
            logger.error(f"Cache read error: {e}")
        return None

    def _set_cache(self, cache_hash: str, provider: str, prompt_data: dict, response_text: str):
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR REPLACE INTO prompt_cache (hash, provider, prompt_data, response_text) VALUES (?, ?, ?, ?)",
                (cache_hash, provider, json.dumps(prompt_data), response_text)
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Cache write error: {e}")

    def _generate_hash(self, system_prompt: str, user_prompt: str, temperature: float, schema_name: Optional[str]) -> str:
        payload = {
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "temperature": temperature,
            "schema_name": schema_name
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Optional[Type[T]] = None,
        temperature: float = 0.0,
        use_cache: bool = True
    ) -> Any:
        schema_name = response_model.__name__ if response_model else None
        cache_hash = self._generate_hash(system_prompt, user_prompt, temperature, schema_name)
        
        if use_cache:
            cached_val = self._get_cache(cache_hash)
            if cached_val:
                if response_model:
                    return response_model.model_validate_json(cached_val)
                return cached_val

        response_text = ""
        prompt_data = {
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "temperature": temperature,
            "schema_name": schema_name
        }

        try:
            if self.provider == "anthropic":
                response_text = self._call_anthropic(system_prompt, user_prompt, response_model, temperature)
            elif self.provider == "gemini":
                response_text = self._call_gemini(system_prompt, user_prompt, response_model, temperature)
            else:
                response_text = self._call_mock(system_prompt, user_prompt, response_model)
        except Exception as e:
            logger.error(f"LLM API call failed with provider '{self.provider}': {e}. Falling back to Mock Fallback Mode.")
            response_text = self._call_mock(system_prompt, user_prompt, response_model)

        if response_model:
            cleaned_text = response_text.strip()
            if cleaned_text.startswith("```json"):
                cleaned_text = cleaned_text[7:]
            if cleaned_text.endswith("```"):
                cleaned_text = cleaned_text[:-3]
            cleaned_text = cleaned_text.strip()
            
            try:
                validated_obj = response_model.model_validate_json(cleaned_text)
                if use_cache:
                    self._set_cache(cache_hash, self.provider, prompt_data, cleaned_text)
                return validated_obj
            except Exception as e:
                logger.error(f"Pydantic validation failed on LLM output. Error: {e}\nOutput: {cleaned_text}")
                raise ValueError(f"LLM returned invalid structure: {e}")
        else:
            if use_cache:
                self._set_cache(cache_hash, self.provider, prompt_data, response_text)
            return response_text

    def _call_gemini(self, system_prompt: str, user_prompt: str, response_model: Optional[Type[T]], temperature: float) -> str:
        model_name = "gemini-1.5-flash"
        generation_config = {"temperature": temperature}
        if response_model:
            generation_config["response_mime_type"] = "application/json"
            generation_config["response_schema"] = response_model

        model = self.genai.GenerativeModel(
            model_name=model_name,
            system_instruction=system_prompt
        )
        response = model.generate_content(
            user_prompt,
            generation_config=self.genai.GenerationConfig(**generation_config)
        )
        return response.text

    def _call_anthropic(self, system_prompt: str, user_prompt: str, response_model: Optional[Type[T]], temperature: float) -> str:
        model_name = "claude-3-5-sonnet-20241022"
        if response_model:
            schema = response_model.model_json_schema()
            tool_definition = {
                "name": "generate_structured_output",
                "description": f"Generates a {response_model.__name__} structured response.",
                "input_schema": schema
            }
            response = self.anthropic_client.messages.create(
                model=model_name,
                max_tokens=4000,
                temperature=temperature,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
                tools=[tool_definition],
                tool_choice={"type": "tool", "name": "generate_structured_output"}
            )
            for content in response.content:
                if content.type == "tool_use":
                    return json.dumps(content.input)
            raise ValueError("Anthropic failed to call the structured tool.")
        else:
            response = self.anthropic_client.messages.create(
                model=model_name,
                max_tokens=4000,
                temperature=temperature,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}]
            )
            return response.content[0].text

    def _call_mock(self, system_prompt: str, user_prompt: str, response_model: Optional[Type[BaseModel]]) -> str:
        """Fallback mock generator to make the dashboard functional out-of-the-box."""
        if not response_model:
            return "Mock text response"
            
        model_name = response_model.__name__
        prompt_lower = user_prompt.lower()
        
        # Avoid "productivity" matching "product"
        clean_prompt = prompt_lower.replace("productivity", "prod")
        
        # Determine prompt domain
        if "agri" in clean_prompt or "farm" in clean_prompt or "crop" in clean_prompt:
            domain = "agriculture"
        elif "storefront" in clean_prompt or "shopping" in clean_prompt or "ecommerce" in clean_prompt or "product" in clean_prompt or "cart" in clean_prompt:
            domain = "ecommerce"
        elif "ticket" in clean_prompt or "support" in clean_prompt or "desk" in clean_prompt:
            domain = "support"
        elif "premium" in clean_prompt or "payment" in clean_prompt or "gate" in clean_prompt:
            domain = "payments"
        elif "task" in clean_prompt or "todo" in clean_prompt or "incomplete" in clean_prompt or "deadline" in clean_prompt:
            domain = "tasks"
        else:
            domain = "crm"
            
        if model_name == "IntentModel":
            if domain == "agriculture":
                return json.dumps({
                    "raw_prompt": user_prompt,
                    "app_goal": "An agricultural task and crop management dashboard for farmers.",
                    "entities": ["CropTask"],
                    "explicit_features": ["dashboard", "task list", "add task form"],
                    "implied_features": ["crop tracking", "status updates"],
                    "ambiguities": [],
                    "confidence": 1.0
                })
            elif domain == "ecommerce":
                return json.dumps({
                    "raw_prompt": user_prompt,
                    "app_goal": "An e-commerce storefront with products list and admin management.",
                    "entities": ["Product"],
                    "explicit_features": ["storefront", "products list", "add product form"],
                    "implied_features": ["inventory management", "price logs"],
                    "ambiguities": [],
                    "confidence": 1.0
                })
            elif domain == "support":
                return json.dumps({
                    "raw_prompt": user_prompt,
                    "app_goal": "An IT support ticket helpdesk for tracking and resolving issues.",
                    "entities": ["Ticket"],
                    "explicit_features": ["ticket registry", "file ticket form", "dashboard metrics"],
                    "implied_features": ["ticket status tracking", "agent allocation"],
                    "ambiguities": [],
                    "confidence": 1.0
                })
            elif domain == "payments":
                return json.dumps({
                    "raw_prompt": user_prompt,
                    "app_goal": "Premium gated content app with payments simulated by premium role access.",
                    "entities": ["PremiumContent"],
                    "explicit_features": ["content feed", "add content form", "premium gate"],
                    "implied_features": ["role-based gating", "mock checkout button"],
                    "ambiguities": [],
                    "confidence": 1.0
                })
            elif domain == "tasks":
                return json.dumps({
                    "raw_prompt": user_prompt,
                    "app_goal": "A task tracking and to-do application with custom deadlines.",
                    "entities": ["TaskItem"],
                    "explicit_features": ["dashboard", "task list", "add task form"],
                    "implied_features": ["status tracking", "sqlite backend"],
                    "ambiguities": [],
                    "confidence": 1.0
                })
            else:
                return json.dumps({
                    "raw_prompt": user_prompt,
                    "app_goal": "A custom compiled CRUD CRM application for business contacts.",
                    "entities": ["Contact"],
                    "explicit_features": ["dashboard", "role-based access", "contacts list"],
                    "implied_features": ["user login", "SQLite database", "role verification"],
                    "ambiguities": [],
                    "confidence": 1.0
                })
                
        elif model_name == "ArchitectureModel":
            if domain == "agriculture":
                return json.dumps({
                    "entities": [
                        {
                            "name": "CropTask",
                            "description": "Tasks for specific crops on the farm",
                            "fields": [
                                {"name": "crop_name", "type": "string", "description": "Name of crop"},
                                {"name": "task_description", "type": "string", "description": "What needs to be done"},
                                {"name": "status", "type": "string", "description": "Pending or Completed"}
                            ]
                        }
                    ],
                    "relationships": [],
                    "roles": ["Admin", "Farmer"],
                    "user_flows": [
                        {
                            "role": "Admin",
                            "flow_name": "Manage Farm Tasks",
                            "steps": ["View task dashboard", "Create farm tasks"]
                        }
                    ]
                })
            elif domain == "ecommerce":
                return json.dumps({
                    "entities": [
                        {
                            "name": "Product",
                            "description": "Catalog of products for sale",
                            "fields": [
                                {"name": "title", "type": "string", "description": "Product title"},
                                {"name": "price", "type": "float", "description": "Product price in USD"},
                                {"name": "category", "type": "string", "description": "Product category"}
                            ]
                        }
                    ],
                    "relationships": [],
                    "roles": ["Admin", "Customer"],
                    "user_flows": [
                        {
                            "role": "Admin",
                            "flow_name": "Manage Inventory",
                            "steps": ["View storefront", "Add new products"]
                        }
                    ]
                })
            elif domain == "support":
                return json.dumps({
                    "entities": [
                        {
                            "name": "Ticket",
                            "description": "IT support tickets filed by employees",
                            "fields": [
                                {"name": "subject", "type": "string", "description": "Issue summary"},
                                {"name": "status", "type": "string", "description": "Open/In Progress/Closed"},
                                {"name": "priority", "type": "string", "description": "Low/Medium/High"}
                            ]
                        }
                    ],
                    "relationships": [],
                    "roles": ["Manager", "Agent"],
                    "user_flows": [
                        {
                            "role": "Manager",
                            "flow_name": "Audit Helpdesk",
                            "steps": ["View SLA dashboard", "Create tickets"]
                        }
                    ]
                })
            elif domain == "payments":
                return json.dumps({
                    "entities": [
                        {
                            "name": "PremiumContent",
                            "description": "Gated content items",
                            "fields": [
                                {"name": "title", "type": "string", "description": "Content title"},
                                {"name": "details", "type": "string", "description": "Detailed body"},
                                {"name": "premium_only", "type": "boolean", "description": "Is this gated?"}
                            ]
                        }
                    ],
                    "relationships": [],
                    "roles": ["Premium", "Free"],
                    "user_flows": [
                        {
                            "role": "Premium",
                            "flow_name": "View premium resources",
                            "steps": ["Log in", "Access gated content table"]
                        }
                    ]
                })
            elif domain == "tasks":
                return json.dumps({
                    "entities": [
                        {
                            "name": "TaskItem",
                            "description": "To-do list tasks",
                            "fields": [
                                {"name": "title", "type": "string", "description": "Task summary"},
                                {"name": "status", "type": "string", "description": "Pending/Completed"},
                                {"name": "due_date", "type": "string", "description": "Deadline YYYY-MM-DD"}
                            ]
                        }
                    ],
                    "relationships": [],
                    "roles": ["Admin", "User"],
                    "user_flows": [
                        {
                            "role": "Admin",
                            "flow_name": "Task Manager Flow",
                            "steps": ["Check task items", "Create new tasks"]
                        }
                    ]
                })
            else:
                return json.dumps({
                    "entities": [
                        {
                            "name": "Contact",
                            "description": "User business contacts list",
                            "fields": [
                                {"name": "name", "type": "string", "description": "Full name"},
                                {"name": "email", "type": "string", "description": "Email address"},
                                {"name": "phone", "type": "string", "description": "Phone number"}
                            ]
                        }
                    ],
                    "relationships": [],
                    "roles": ["Admin", "User"],
                    "user_flows": [
                        {
                            "role": "Admin",
                            "flow_name": "Manage Contacts",
                            "steps": ["Login", "View dashboard metrics", "Create/Delete contacts"]
                        }
                    ]
                })
                
        elif model_name == "DBSchema":
            tname = "crop_tasks" if domain == "agriculture" else "products" if domain == "ecommerce" else "tickets" if domain == "support" else "premium_contents" if domain == "payments" else "task_items" if domain == "tasks" else "contacts"
            if domain == "agriculture":
                cols = [
                    {"name": "id", "type": "INTEGER", "primary_key": True, "nullable": False},
                    {"name": "crop_name", "type": "VARCHAR", "primary_key": False, "nullable": False},
                    {"name": "task_description", "type": "VARCHAR", "primary_key": False, "nullable": False},
                    {"name": "status", "type": "VARCHAR", "primary_key": False, "nullable": False}
                ]
            elif domain == "ecommerce":
                cols = [
                    {"name": "id", "type": "INTEGER", "primary_key": True, "nullable": False},
                    {"name": "title", "type": "VARCHAR", "primary_key": False, "nullable": False},
                    {"name": "price", "type": "FLOAT", "primary_key": False, "nullable": False},
                    {"name": "category", "type": "VARCHAR", "primary_key": False, "nullable": True}
                ]
            elif domain == "support":
                cols = [
                    {"name": "id", "type": "INTEGER", "primary_key": True, "nullable": False},
                    {"name": "subject", "type": "VARCHAR", "primary_key": False, "nullable": False},
                    {"name": "status", "type": "VARCHAR", "primary_key": False, "nullable": False},
                    {"name": "priority", "type": "VARCHAR", "primary_key": False, "nullable": False}
                ]
            elif domain == "payments":
                cols = [
                    {"name": "id", "type": "INTEGER", "primary_key": True, "nullable": False},
                    {"name": "title", "type": "VARCHAR", "primary_key": False, "nullable": False},
                    {"name": "details", "type": "VARCHAR", "primary_key": False, "nullable": False},
                    {"name": "premium_only", "type": "BOOLEAN", "primary_key": False, "nullable": False}
                ]
            elif domain == "tasks":
                cols = [
                    {"name": "id", "type": "INTEGER", "primary_key": True, "nullable": False},
                    {"name": "title", "type": "VARCHAR", "primary_key": False, "nullable": False},
                    {"name": "status", "type": "VARCHAR", "primary_key": False, "nullable": False},
                    {"name": "due_date", "type": "VARCHAR", "primary_key": False, "nullable": True}
                ]
            else:
                cols = [
                    {"name": "id", "type": "INTEGER", "primary_key": True, "nullable": False},
                    {"name": "name", "type": "VARCHAR", "primary_key": False, "nullable": False},
                    {"name": "email", "type": "VARCHAR", "primary_key": False, "nullable": True},
                    {"name": "phone", "type": "VARCHAR", "primary_key": False, "nullable": True}
                ]
            return json.dumps({
                "tables": [
                    {
                        "name": tname,
                        "columns": cols,
                        "indexes": []
                    }
                ]
            })
            
        elif model_name == "APISchema":
            tname = "crop_tasks" if domain == "agriculture" else "products" if domain == "ecommerce" else "tickets" if domain == "support" else "premium_contents" if domain == "payments" else "task_items" if domain == "tasks" else "contacts"
            path = f"/api/{tname}"
            
            if domain == "agriculture":
                get_fields = [{"name": "id", "type": "integer"}, {"name": "crop_name", "type": "string"}, {"name": "task_description", "type": "string"}, {"name": "status", "type": "string"}]
                post_req = [{"name": "crop_name", "type": "string", "required": True}, {"name": "task_description", "type": "string", "required": True}, {"name": "status", "type": "string", "required": True}]
                roles_all = ["Admin", "Farmer"]
                roles_admin = ["Admin"]
            elif domain == "ecommerce":
                get_fields = [{"name": "id", "type": "integer"}, {"name": "title", "type": "string"}, {"name": "price", "type": "float"}, {"name": "category", "type": "string"}]
                post_req = [{"name": "title", "type": "string", "required": True}, {"name": "price", "type": "float", "required": True}, {"name": "category", "type": "string", "required": False}]
                roles_all = ["Admin", "Customer"]
                roles_admin = ["Admin"]
            elif domain == "support":
                get_fields = [{"name": "id", "type": "integer"}, {"name": "subject", "type": "string"}, {"name": "status", "type": "string"}, {"name": "priority", "type": "string"}]
                post_req = [{"name": "subject", "type": "string", "required": True}, {"name": "status", "type": "string", "required": True}, {"name": "priority", "type": "string", "required": True}]
                roles_all = ["Manager", "Agent"]
                roles_admin = ["Manager"]
            elif domain == "payments":
                get_fields = [{"name": "id", "type": "integer"}, {"name": "title", "type": "string"}, {"name": "details", "type": "string"}, {"name": "premium_only", "type": "boolean"}]
                post_req = [{"name": "title", "type": "string", "required": True}, {"name": "details", "type": "string", "required": True}, {"name": "premium_only", "type": "boolean", "required": True}]
                roles_all = ["Premium", "Free"]
                roles_admin = ["Premium"]
            elif domain == "tasks":
                get_fields = [{"name": "id", "type": "integer"}, {"name": "title", "type": "string"}, {"name": "status", "type": "string"}, {"name": "due_date", "type": "string"}]
                post_req = [{"name": "title", "type": "string", "required": True}, {"name": "status", "type": "string", "required": True}, {"name": "due_date", "type": "string", "required": False}]
                roles_all = ["Admin", "User"]
                roles_admin = ["Admin"]
            else:
                get_fields = [{"name": "id", "type": "integer"}, {"name": "name", "type": "string"}, {"name": "email", "type": "string"}, {"name": "phone", "type": "string"}]
                post_req = [{"name": "name", "type": "string", "required": True}, {"name": "email", "type": "string", "required": False}, {"name": "phone", "type": "string", "required": False}]
                roles_all = ["Admin", "User"]
                roles_admin = ["Admin"]
                
            return json.dumps({
                "endpoints": [
                    {
                        "path": path,
                        "method": "GET",
                        "description": f"Get all items for {domain}",
                        "request_body_fields": [],
                        "response_fields": get_fields,
                        "db_operations": [
                            {"table": tname, "operation": "select"}
                        ],
                        "required_roles": roles_all
                    },
                    {
                        "path": path,
                        "method": "POST",
                        "description": f"Create new item for {domain}",
                        "request_body_fields": post_req,
                        "response_fields": [{"name": "id", "type": "integer"}, {"name": "success", "type": "boolean"}],
                        "db_operations": [
                            {"table": tname, "operation": "insert"}
                        ],
                        "required_roles": roles_admin
                    },
                    {
                        "path": f"{path}/{{id}}",
                        "method": "DELETE",
                        "description": f"Delete item for {domain}",
                        "request_body_fields": [],
                        "response_fields": [],
                        "db_operations": [
                            {"table": tname, "operation": "delete"}
                        ],
                        "required_roles": roles_admin
                    }
                ]
            })
            
        elif model_name == "UISchema":
            tname = "crop_tasks" if domain == "agriculture" else "products" if domain == "ecommerce" else "tickets" if domain == "support" else "premium_contents" if domain == "payments" else "task_items" if domain == "tasks" else "contacts"
            api_call = f"/api/{tname}"
            
            if domain == "agriculture":
                p1_name, p2_name = "Farm Tasks", "Add Farm Task"
                card_title, card_val, card_desc = "Total Tasks", "8", "Active crop tasks"
                tbl_title = "Crop Management Task List"
                tbl_headers = ["ID", "Crop Name", "Task Description", "Status"]
                tbl_fields = ["id", "crop_name", "task_description", "status"]
                frm_title = "Record New Crop Task"
                frm_fields = [
                    {"name": "crop_name", "type": "string", "required": True, "label": "Crop Name (e.g. Wheat, Potato)"},
                    {"name": "task_description", "type": "string", "required": True, "label": "Task Description"},
                    {"name": "status", "type": "string", "required": True, "label": "Initial Status (Pending/Completed)"}
                ]
                roles_all = ["Admin", "Farmer"]
                roles_admin = ["Admin"]
            elif domain == "ecommerce":
                p1_name, p2_name = "Catalog Storefront", "Add Catalog Item"
                card_title, card_val, card_desc = "Products Listed", "142", "Active items in store catalog"
                tbl_title = "E-Commerce Catalog Registry"
                tbl_headers = ["ID", "Product Title", "Price (USD)", "Category"]
                tbl_fields = ["id", "title", "price", "category"]
                frm_title = "Add Product to Catalog"
                frm_fields = [
                    {"name": "title", "type": "string", "required": True, "label": "Product Title"},
                    {"name": "price", "type": "float", "required": True, "label": "Price (USD)"},
                    {"name": "category", "type": "string", "required": False, "label": "Product Category"}
                ]
                roles_all = ["Admin", "Customer"]
                roles_admin = ["Admin"]
            elif domain == "support":
                p1_name, p2_name = "IT Helpdesk Panel", "File Helpdesk Ticket"
                card_title, card_val, card_desc = "Active Tickets", "32", "Support tickets pending resolution"
                tbl_title = "Helpdesk Support Ticket List"
                tbl_headers = ["ID", "Subject Summary", "Status", "Priority"]
                tbl_fields = ["id", "subject", "status", "priority"]
                frm_title = "Submit Support Ticket"
                frm_fields = [
                    {"name": "subject", "type": "string", "required": True, "label": "Issue Subject Summary"},
                    {"name": "status", "type": "string", "required": True, "label": "Initial Status (Open/In Progress)"},
                    {"name": "priority", "type": "string", "required": True, "label": "SLA Priority (Low/Medium/High)"}
                ]
                roles_all = ["Manager", "Agent"]
                roles_admin = ["Manager"]
            elif domain == "payments":
                p1_name, p2_name = "Gated Resource Feed", "Submit Premium Item"
                card_title, card_val, card_desc = "Items in Feed", "6", "Premium gated documents"
                tbl_title = "Premium Gated Content Feed"
                tbl_headers = ["ID", "Resource Title", "Details snippet", "Is Premium?"]
                tbl_fields = ["id", "title", "details", "premium_only"]
                frm_title = "Publish Gated Document"
                frm_fields = [
                    {"name": "title", "type": "string", "required": True, "label": "Resource Title"},
                    {"name": "details", "type": "string", "required": True, "label": "Details snippet"},
                    {"name": "premium_only", "type": "boolean", "required": True, "label": "Premium Account Required? (True/False)"}
                ]
                roles_all = ["Premium", "Free"]
                roles_admin = ["Premium"]
            elif domain == "tasks":
                p1_name, p2_name = "Personal Task Tracker", "Create New Task"
                card_title, card_val, card_desc = "Unfinished Tasks", "12", "Items remaining in backlog"
                tbl_title = "Sprint Task Registry"
                tbl_headers = ["ID", "Task Title", "Status", "Due Date"]
                tbl_fields = ["id", "title", "status", "due_date"]
                frm_title = "Add Task to Sprint"
                frm_fields = [
                    {"name": "title", "type": "string", "required": True, "label": "Task Title Summary"},
                    {"name": "status", "type": "string", "required": True, "label": "Task Status (Pending/Active)"},
                    {"name": "due_date", "type": "string", "required": False, "label": "Due Date Deadline"}
                ]
                roles_all = ["Admin", "User"]
                roles_admin = ["Admin"]
            else:
                p1_name, p2_name = "Contact Registry Dashboard", "Create CRM Record"
                card_title, card_val, card_desc = "Total Leads", "24", "Active client leads in CRM"
                tbl_title = "CRM Business Contacts Registry"
                tbl_headers = ["ID", "Contact Name", "Email Address", "Phone Number"]
                tbl_fields = ["id", "name", "email", "phone"]
                frm_title = "Insert New CRM Entry"
                frm_fields = [
                    {"name": "name", "type": "string", "required": True, "label": "Full Name"},
                    {"name": "email", "type": "string", "required": False, "label": "Email Address"},
                    {"name": "phone", "type": "string", "required": False, "label": "Phone Number"}
                ]
                roles_all = ["Admin", "User"]
                roles_admin = ["Admin"]
                
            return json.dumps({
                "pages": [
                    {
                        "name": p1_name,
                        "route": "/",
                        "layout": "dashboard",
                        "required_roles": roles_all,
                        "components": [
                          {
                            "id": "stats-top",
                            "type": "stats_card",
                            "title": card_title,
                            "props": {"value": card_val, "description": card_desc}
                          },
                          {
                            "id": "main-table",
                            "type": "table",
                            "title": tbl_title,
                            "props": {
                              "headers": tbl_headers,
                              "fields": tbl_fields
                            },
                            "api_call": api_call,
                            "api_method": "GET"
                          }
                        ]
                    },
                    {
                        "name": p2_name,
                        "route": "/add",
                        "layout": "dashboard",
                        "required_roles": roles_admin,
                        "components": [
                          {
                            "id": "main-form",
                            "type": "form",
                            "title": frm_title,
                            "props": {
                              "fields": frm_fields
                            },
                            "api_call": api_call,
                            "api_method": "POST"
                          }
                        ]
                    }
                ]
            })
            
        elif model_name == "AuthSchema":
            tname = "crop_tasks" if domain == "agriculture" else "products" if domain == "ecommerce" else "tickets" if domain == "support" else "premium_contents" if domain == "payments" else "task_items" if domain == "tasks" else "contacts"
            api_call = f"/api/{tname}"
            
            if domain == "agriculture":
                roles = [{"name": "Admin", "permissions": ["*"]}, {"name": "Farmer", "permissions": ["read"]}]
                rules = [{"resource": "/add", "allowed_roles": ["Admin"]}, {"resource": api_call, "allowed_roles": ["Admin", "Farmer"]}]
            elif domain == "ecommerce":
                roles = [{"name": "Admin", "permissions": ["*"]}, {"name": "Customer", "permissions": ["read"]}]
                rules = [{"resource": "/add", "allowed_roles": ["Admin"]}, {"resource": api_call, "allowed_roles": ["Admin", "Customer"]}]
            elif domain == "support":
                roles = [{"name": "Manager", "permissions": ["*"]}, {"name": "Agent", "permissions": ["read"]}]
                rules = [{"resource": "/add", "allowed_roles": ["Manager"]}, {"resource": api_call, "allowed_roles": ["Manager", "Agent"]}]
            elif domain == "payments":
                roles = [{"name": "Premium", "permissions": ["*"]}, {"name": "Free", "permissions": ["read"]}]
                rules = [{"resource": "/add", "allowed_roles": ["Premium"]}, {"resource": api_call, "allowed_roles": ["Premium", "Free"]}]
            elif domain == "tasks":
                roles = [{"name": "Admin", "permissions": ["*"]}, {"name": "User", "permissions": ["read"]}]
                rules = [{"resource": "/add", "allowed_roles": ["Admin"]}, {"resource": api_call, "allowed_roles": ["Admin", "User"]}]
            else:
                roles = [{"name": "Admin", "permissions": ["*"]}, {"name": "User", "permissions": ["read"]}]
                rules = [{"resource": "/add", "allowed_roles": ["Admin"]}, {"resource": api_call, "allowed_roles": ["Admin", "User"]}]
                
            return json.dumps({
                "roles": roles,
                "gated_rules": rules
            })
            
        elif model_name == "PageSchema":
            tname = "crop_tasks" if domain == "agriculture" else "products" if domain == "ecommerce" else "tickets" if domain == "support" else "premium_contents" if domain == "payments" else "task_items" if domain == "tasks" else "contacts"
            api_call = f"/api/{tname}"
            tbl_title = "Dynamic Dashboard Grid"
            
            if domain == "agriculture":
                tbl_headers = ["ID", "Crop Name", "Task Description", "Status"]
                tbl_fields = ["id", "crop_name", "task_description", "status"]
                roles_all = ["Admin", "Farmer"]
            elif domain == "ecommerce":
                tbl_headers = ["ID", "Product Title", "Price (USD)", "Category"]
                tbl_fields = ["id", "title", "price", "category"]
                roles_all = ["Admin", "Customer"]
            elif domain == "support":
                tbl_headers = ["ID", "Subject Summary", "Status", "Priority"]
                tbl_fields = ["id", "subject", "status", "priority"]
                roles_all = ["Manager", "Agent"]
            elif domain == "payments":
                tbl_headers = ["ID", "Resource Title", "Details snippet", "Is Premium?"]
                tbl_fields = ["id", "title", "details", "premium_only"]
                roles_all = ["Premium", "Free"]
            elif domain == "tasks":
                tbl_headers = ["ID", "Task Title", "Status", "Due Date"]
                tbl_fields = ["id", "title", "status", "due_date"]
                roles_all = ["Admin", "User"]
            else:
                tbl_headers = ["ID", "Contact Name", "Email Address", "Phone Number"]
                tbl_fields = ["id", "name", "email", "phone"]
                roles_all = ["Admin", "User"]
                
            return json.dumps({
                "name": "Dashboard",
                "route": "/",
                "layout": "dashboard",
                "required_roles": roles_all,
                "components": [
                    {
                        "id": "main-table",
                        "type": "table",
                        "title": tbl_title,
                        "props": {
                            "headers": tbl_headers,
                            "fields": tbl_fields
                        },
                        "api_call": api_call,
                        "api_method": "GET"
                    }
                ]
            })
            
        elif model_name == "EndpointSchema":
            tname = "crop_tasks" if domain == "agriculture" else "products" if domain == "ecommerce" else "tickets" if domain == "support" else "premium_contents" if domain == "payments" else "task_items" if domain == "tasks" else "contacts"
            api_call = f"/api/{tname}"
            roles_all = ["Manager", "Agent"] if domain == "support" else ["Premium", "Free"] if domain == "payments" else ["Admin", "Farmer"] if domain == "agriculture" else ["Admin", "Customer"] if domain == "ecommerce" else ["Admin", "User"]
            
            return json.dumps({
                "path": api_call,
                "method": "GET",
                "description": f"Gated API Endpoint for {domain}",
                "request_body_fields": [],
                "response_fields": [],
                "db_operations": [{"table": tname, "operation": "select"}],
                "required_roles": roles_all
            })
            
        elif model_name == "TableSchema":
            tname = "crop_tasks" if domain == "agriculture" else "products" if domain == "ecommerce" else "tickets" if domain == "support" else "premium_contents" if domain == "payments" else "task_items" if domain == "tasks" else "contacts"
            
            if domain == "agriculture":
                cols = [{"name": "id", "type": "INTEGER", "primary_key": True}, {"name": "crop_name", "type": "VARCHAR", "nullable": False}, {"name": "task_description", "type": "VARCHAR", "nullable": False}, {"name": "status", "type": "VARCHAR", "nullable": False}]
            elif domain == "ecommerce":
                cols = [{"name": "id", "type": "INTEGER", "primary_key": True}, {"name": "title", "type": "VARCHAR", "nullable": False}, {"name": "price", "type": "FLOAT", "nullable": False}, {"name": "category", "type": "VARCHAR", "nullable": True}]
            elif domain == "support":
                cols = [{"name": "id", "type": "INTEGER", "primary_key": True}, {"name": "subject", "type": "VARCHAR", "nullable": False}, {"name": "status", "type": "VARCHAR", "nullable": False}, {"name": "priority", "type": "VARCHAR", "nullable": False}]
            elif domain == "payments":
                cols = [{"name": "id", "type": "INTEGER", "primary_key": True}, {"name": "title", "type": "VARCHAR", "nullable": False}, {"name": "details", "type": "VARCHAR", "nullable": False}, {"name": "premium_only", "type": "BOOLEAN", "nullable": False}]
            elif domain == "tasks":
                cols = [{"name": "id", "type": "INTEGER", "primary_key": True}, {"name": "title", "type": "VARCHAR", "nullable": False}, {"name": "status", "type": "VARCHAR", "nullable": False}, {"name": "due_date", "type": "VARCHAR", "nullable": True}]
            else:
                cols = [{"name": "id", "type": "INTEGER", "primary_key": True}, {"name": "name", "type": "VARCHAR", "nullable": False}]
                
            return json.dumps({
                "name": tname,
                "columns": cols,
                "indexes": []
            })
            
        elif model_name == "GatedRuleSchema":
            tname = "crop_tasks" if domain == "agriculture" else "products" if domain == "ecommerce" else "tickets" if domain == "support" else "premium_contents" if domain == "payments" else "task_items" if domain == "tasks" else "contacts"
            api_call = f"/api/{tname}"
            roles_all = ["Manager", "Agent"] if domain == "support" else ["Premium", "Free"] if domain == "payments" else ["Admin", "Farmer"] if domain == "agriculture" else ["Admin", "Customer"] if domain == "ecommerce" else ["Admin", "User"]
            
            return json.dumps({
                "resource": api_call,
                "allowed_roles": roles_all
            })
            
        raise ValueError(f"Unknown mock model requested: {model_name}")

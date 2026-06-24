from pydantic import BaseModel, Field
from backend.schemas.intent import IntentModel
from backend.schemas.architecture import ArchitectureModel
from backend.schemas.ui_schema import UISchema
from backend.schemas.api_schema import APISchema
from backend.schemas.db_schema import DBSchema
from backend.schemas.auth_schema import AuthSchema

class AppConfigModel(BaseModel):
    app_name: str = Field(..., description="The name of the compiled application.")
    intent: IntentModel = Field(..., description="The extracted user intent and goal.")
    architecture: ArchitectureModel = Field(..., description="The system architecture blueprint.")
    ui: UISchema = Field(..., description="The front-end page layouts and components.")
    api: APISchema = Field(..., description="The backend API endpoints and DB operations.")
    db: DBSchema = Field(..., description="The database tables and relations.")
    auth: AuthSchema = Field(..., description="The security roles and gated rules.")

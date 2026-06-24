from pydantic import BaseModel, Field
from typing import List, Optional

class RoleSchema(BaseModel):
    name: str = Field(..., description="Role name (e.g., 'Admin', 'User', 'Premium').")
    permissions: List[str] = Field(..., description="List of fine-grained access permissions.")

class GatedRuleSchema(BaseModel):
    resource: str = Field(..., description="The UI page route or API path to restrict.")
    allowed_roles: List[str] = Field(..., description="List of roles allowed access.")
    redirect_url: Optional[str] = Field(None, description="UI route to redirect to if access is denied.")

class AuthSchema(BaseModel):
    roles: List[RoleSchema] = Field(..., description="Roles defined in the system.")
    gated_rules: List[GatedRuleSchema] = Field(default_factory=list, description="Access control gate rules for frontend/backend paths.")

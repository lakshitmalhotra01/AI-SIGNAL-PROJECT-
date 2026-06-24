from pydantic import BaseModel, Field
from typing import List, Literal

class EntityField(BaseModel):
    name: str = Field(..., description="Name of the field (snake_case).")
    type: str = Field(..., description="Data type of the field (string, integer, float, boolean, datetime).")
    description: str = Field(..., description="Purpose or description of this field.")

class EntityDefinition(BaseModel):
    name: str = Field(..., description="Name of the entity (PascalCase, singular, e.g. UserProfile).")
    description: str = Field(..., description="Description of the entity's purpose in the application.")
    fields: List[EntityField] = Field(..., description="List of properties/fields for this entity.")

class RelationshipDefinition(BaseModel):
    from_entity: str = Field(..., description="The source entity name.")
    to_entity: str = Field(..., description="The target entity name.")
    type: Literal["one-to-one", "one-to-many", "many-to-many"] = Field(..., description="Type of cardinality relationship.")

class UserFlow(BaseModel):
    role: str = Field(..., description="The role executing this flow.")
    flow_name: str = Field(..., description="Name of the user journey or workflow.")
    steps: List[str] = Field(..., description="Step-by-step description of user actions.")

class ArchitectureModel(BaseModel):
    entities: List[EntityDefinition] = Field(..., description="Data models / entities designed for the system.")
    relationships: List[RelationshipDefinition] = Field(..., description="Foreign key and relational links.")
    roles: List[str] = Field(..., description="System user roles derived from requirements (e.g., Admin, User).")
    user_flows: List[UserFlow] = Field(..., description="Step-by-step actions mapped to specific user roles.")

from pydantic import BaseModel, Field
from typing import List, Optional, Literal

class FieldSchema(BaseModel):
    name: str = Field(..., description="Field name.")
    type: str = Field(..., description="Field data type (string, integer, float, boolean, list, object).")
    required: bool = Field(default=True, description="Is the field mandatory?")

class DBOperationSchema(BaseModel):
    table: str = Field(..., description="Table targeted by this operation.")
    operation: Literal["select", "insert", "update", "delete"] = Field(..., description="CRUD operation type.")
    query_conditions: Optional[str] = Field(None, description="SQL conditions filter (e.g., 'id = :id', 'user_id = :user_id').")

class EndpointSchema(BaseModel):
    path: str = Field(..., description="The HTTP route path (e.g., '/api/contacts', '/api/contacts/{id}').")
    method: Literal["GET", "POST", "PUT", "DELETE"] = Field(..., description="HTTP Method.")
    description: str = Field(..., description="What this endpoint does.")
    request_body_fields: List[FieldSchema] = Field(default_factory=list, description="Fields required in HTTP Request body.")
    response_fields: List[FieldSchema] = Field(default_factory=list, description="Fields returned in HTTP Response body.")
    db_operations: List[DBOperationSchema] = Field(default_factory=list, description="Associated database reads/writes.")
    required_roles: List[str] = Field(default_factory=list, description="Security roles allowed to access this route.")

class APISchema(BaseModel):
    endpoints: List[EndpointSchema] = Field(..., description="List of API routes available in the system.")

from pydantic import BaseModel, Field
from typing import List, Optional, Any, Dict

class UIComponentSchema(BaseModel):
    id: str = Field(..., description="Unique component identifier (e.g. 'contacts-table').")
    type: str = Field(..., description="Component type (e.g. table, form, stats_card, chart, button, text, nav_link).")
    title: str = Field(..., description="Display title for the component.")
    props: Dict[str, Any] = Field(default_factory=dict, description="Custom properties like headers, input field types, labels, etc.")
    api_call: Optional[str] = Field(None, description="The API route path this component queries or submits to.")
    api_method: Optional[str] = Field(None, description="The API HTTP method (GET, POST, etc.) for the endpoint call.")

class PageSchema(BaseModel):
    name: str = Field(..., description="Page title/name.")
    route: str = Field(..., description="Browser routing path (e.g., '/', '/contacts', '/settings').")
    layout: str = Field(default="dashboard", description="Layout wrapper type (e.g., 'dashboard', 'auth', 'blank').")
    required_roles: List[str] = Field(default_factory=list, description="Roles permitted to view this page.")
    components: List[UIComponentSchema] = Field(..., description="Interactive UI elements on the page.")

class UISchema(BaseModel):
    pages: List[PageSchema] = Field(..., description="List of views/pages in the application UI.")

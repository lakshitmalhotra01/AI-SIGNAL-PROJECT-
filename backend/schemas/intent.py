from pydantic import BaseModel, Field
from typing import List, Optional, Literal

class AmbiguityFlag(BaseModel):
    field: str = Field(..., description="The name of the feature, role, or concept that is ambiguous.")
    issue: str = Field(..., description="Explanation of why this is ambiguous (e.g., conflicting requirements, missing access rules).")
    resolution: Literal["asked_user", "assumed"] = Field(..., description="Whether the system resolved it via an assumption or flags it for user clarification.")
    assumption_made: Optional[str] = Field(None, description="The default assumption made by the system to continue compile pipeline.")

class IntentModel(BaseModel):
    raw_prompt: str = Field(..., description="The raw natural language prompt from the user.")
    app_goal: str = Field(..., description="High-level description of what the application aims to accomplish.")
    entities: List[str] = Field(..., description="Key data entities mentioned in the prompt (e.g., Contact, Order, Ticket).")
    explicit_features: List[str] = Field(..., description="Features explicitly requested (e.g., Google login, email notification).")
    implied_features: List[str] = Field(..., description="Implied features required for operation (e.g., user signup, status auditing).")
    ambiguities: List[AmbiguityFlag] = Field(default_factory=list, description="Flags for vague or conflicting requirements.")
    confidence: float = Field(..., description="Confidence score of the intent extraction (0.0 to 1.0).")

from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field


class UserOut(BaseModel):
    id: int
    name: str
    email: str
    role: str
    workspace_name: str
    avatar_initials: str

    class Config:
        from_attributes = True


class UserUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    workspace_name: Optional[str] = None


class StakeholderBase(BaseModel):
    customer_id: Optional[int] = None
    deal_id: Optional[int] = None
    name: str
    role: str = ""
    email: str = ""
    influence_level: str = "Medium"
    sentiment: str = "Neutral"
    concerns: str = ""
    preferences: str = ""


class StakeholderCreate(StakeholderBase):
    pass


class StakeholderUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    email: Optional[str] = None
    influence_level: Optional[str] = None
    sentiment: Optional[str] = None
    concerns: Optional[str] = None
    preferences: Optional[str] = None


class StakeholderOut(StakeholderBase):
    id: int
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class CustomerBase(BaseModel):
    name: str
    company_name: str
    email: str = ""
    phone: str = ""
    industry: str = ""
    location: str = ""
    preferences: str = ""
    notes: str = ""


class CustomerCreate(CustomerBase):
    pass


class CustomerUpdate(BaseModel):
    name: Optional[str] = None
    company_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    industry: Optional[str] = None
    location: Optional[str] = None
    preferences: Optional[str] = None
    notes: Optional[str] = None


class CustomerOut(CustomerBase):
    id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    deal_count: int = 0
    total_deal_value: float = 0.0
    interaction_count: int = 0

    class Config:
        from_attributes = True


class DealMemoryOut(BaseModel):
    id: int
    deal_id: int
    customer_id: Optional[int] = None
    source_interaction_id: Optional[int] = None
    memory_type: str
    title: str
    content: str
    tags: str = ""
    importance: str = "Medium"
    hindsight_synced: bool = False
    hindsight_bank_id: str = ""
    hindsight_error: str = ""
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ObjectionBase(BaseModel):
    deal_id: int
    customer_id: Optional[int] = None
    interaction_id: Optional[int] = None
    category: str
    description: str
    date_raised: str
    resolution_status: str = "Unresolved"
    previous_responses: str = ""
    successful_approach: str = ""


class ObjectionCreate(ObjectionBase):
    pass


class ObjectionUpdate(BaseModel):
    category: Optional[str] = None
    description: Optional[str] = None
    resolution_status: Optional[str] = None
    previous_responses: Optional[str] = None
    successful_approach: Optional[str] = None


class ObjectionOut(ObjectionBase):
    id: int
    deal_name: str = ""
    customer_name: str = ""
    company_name: str = ""
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class FollowUpBase(BaseModel):
    deal_id: int
    customer_id: Optional[int] = None
    title: str
    due_date: str
    status: str = "Pending"
    priority: str = "Medium"
    suggested_message: str = ""
    notes: str = ""


class FollowUpCreate(FollowUpBase):
    pass


class FollowUpUpdate(BaseModel):
    title: Optional[str] = None
    due_date: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None
    suggested_message: Optional[str] = None
    notes: Optional[str] = None


class FollowUpOut(FollowUpBase):
    id: int
    deal_name: str = ""
    customer_name: str = ""
    company_name: str = ""
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class InteractionBase(BaseModel):
    deal_id: int
    customer_id: Optional[int] = None
    interaction_type: str
    interaction_date: str
    summary: str
    raw_notes: str = ""
    sentiment: str = "Neutral"


class InteractionCreate(InteractionBase):
    pass


class InteractionUpdate(BaseModel):
    interaction_type: Optional[str] = None
    interaction_date: Optional[str] = None
    summary: Optional[str] = None
    raw_notes: Optional[str] = None
    sentiment: Optional[str] = None


class InteractionOut(InteractionBase):
    id: int
    extracted_insights_json: str = "{}"
    extracted_insights: dict[str, Any] = Field(default_factory=dict)
    memory_sync: dict[str, Any] = Field(default_factory=dict)
    deal_name: str = ""
    customer_name: str = ""
    company_name: str = ""
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class RecommendationOut(BaseModel):
    id: int
    deal_id: int
    category: str
    title: str
    description: str
    rationale: str = ""
    priority: str = "High"
    status: str = "Active"
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class DealBase(BaseModel):
    name: str
    customer_id: Optional[int] = None
    customer_name: str
    company_name: str
    customer_email: str = ""
    phone_number: str = ""
    value: float = 0.0
    stage: str = "Lead"
    expected_closing_date: str = ""
    sales_rep: str = "Alex Rivera"
    competitors: str = ""
    notes: str = ""
    risk_status: str = "Low"


class DealCreate(DealBase):
    pass


class DealUpdate(BaseModel):
    name: Optional[str] = None
    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    company_name: Optional[str] = None
    customer_email: Optional[str] = None
    phone_number: Optional[str] = None
    value: Optional[float] = None
    stage: Optional[str] = None
    expected_closing_date: Optional[str] = None
    sales_rep: Optional[str] = None
    competitors: Optional[str] = None
    notes: Optional[str] = None
    risk_status: Optional[str] = None


class DealOut(DealBase):
    id: int
    risk_score: int = 15
    risk_reason: str = ""
    interaction_count: int = 0
    memory_count: int = 0
    unresolved_objections: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class DealDetailOut(DealOut):
    interactions: List[InteractionOut] = Field(default_factory=list)
    memories: List[DealMemoryOut] = Field(default_factory=list)
    objections: List[ObjectionOut] = Field(default_factory=list)
    stakeholders: List[StakeholderOut] = Field(default_factory=list)
    followups: List[FollowUpOut] = Field(default_factory=list)
    recommendations: List[RecommendationOut] = Field(default_factory=list)


class ChatRequest(BaseModel):
    message: str
    deal_id: Optional[int] = None
    conversation_id: Optional[int] = None
    channel: str = "chat"  # chat | voice
    language: str = "en-US"


class ChatResponse(BaseModel):
    conversation_id: int
    message_id: int
    reply: str
    spoken_summary: Optional[str] = None
    mode: str
    memory_backend: str = "sqlite"
    hindsight_used: bool = False
    deal_id: Optional[int] = None
    deal_name: Optional[str] = None
    sources: List[dict[str, Any]] = Field(default_factory=list)
    suggested_followups: List[str] = Field(default_factory=list)


class AIMessageOut(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    mode: str
    channel: str
    deal_id: Optional[int] = None
    sources: List[dict[str, Any]] = Field(default_factory=list)
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AIConversationOut(BaseModel):
    id: int
    deal_id: Optional[int] = None
    channel: str
    title: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    messages: List[AIMessageOut] = Field(default_factory=list)

    class Config:
        from_attributes = True


class SettingsOut(BaseModel):
    demo_mode: bool = False
    ai_provider: str
    resolved_provider: str
    openai_configured: bool
    openai_key_masked: str
    openai_model: str
    openai_base_url: str
    gemini_configured: bool
    gemini_key_masked: str
    gemini_model: str
    hindsight_configured: bool
    hindsight_key_masked: str
    hindsight_base_url: str
    startup_warnings: List[str] = Field(default_factory=list)
    user: UserOut


class SettingsUpdate(BaseModel):
    demo_mode: Optional[bool] = None
    ai_provider: Optional[str] = None
    openai_api_key: Optional[str] = None
    openai_model: Optional[str] = None
    openai_base_url: Optional[str] = None
    gemini_api_key: Optional[str] = None
    gemini_model: Optional[str] = None
    hindsight_api_key: Optional[str] = None
    hindsight_base_url: Optional[str] = None

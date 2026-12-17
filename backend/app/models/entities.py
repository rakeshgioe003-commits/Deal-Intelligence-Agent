from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database.session import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    email = Column(String(180), unique=True, nullable=False)
    role = Column(String(100), default="Senior Account Executive")
    workspace_name = Column(String(140), default="Enterprise Revenue Workspace")
    avatar_initials = Column(String(10), default="AR")
    created_at = Column(DateTime(timezone=True), default=utc_now)


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    company_name = Column(String(180), nullable=False, index=True)
    email = Column(String(180), default="")
    phone = Column(String(60), default="")
    industry = Column(String(120), default="")
    location = Column(String(120), default="")
    preferences = Column(Text, default="")
    notes = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    deals = relationship("Deal", back_populates="customer", cascade="all, delete-orphan")
    interactions = relationship("Interaction", back_populates="customer", cascade="all, delete-orphan")
    stakeholders = relationship("Stakeholder", back_populates="customer", cascade="all, delete-orphan")
    objections = relationship("Objection", back_populates="customer", cascade="all, delete-orphan")
    followups = relationship("FollowUp", back_populates="customer", cascade="all, delete-orphan")


class Deal(Base):
    __tablename__ = "deals"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    customer_name = Column(String(150), nullable=False)
    company_name = Column(String(180), nullable=False, index=True)
    customer_email = Column(String(180), default="")
    phone_number = Column(String(60), default="")
    value = Column(Float, default=0.0)
    stage = Column(String(60), default="Lead", index=True)
    expected_closing_date = Column(String(40), default="")
    sales_rep = Column(String(120), default="Alex Rivera")
    competitors = Column(String(255), default="")
    notes = Column(Text, default="")
    risk_status = Column(String(30), default="Low", index=True)
    risk_score = Column(Integer, default=15)
    risk_reason = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    customer = relationship("Customer", back_populates="deals")
    interactions = relationship("Interaction", back_populates="deal", cascade="all, delete-orphan")
    memories = relationship("DealMemory", back_populates="deal", cascade="all, delete-orphan")
    objections = relationship("Objection", back_populates="deal", cascade="all, delete-orphan")
    stakeholders = relationship("Stakeholder", back_populates="deal", cascade="all, delete-orphan")
    followups = relationship("FollowUp", back_populates="deal", cascade="all, delete-orphan")
    recommendations = relationship("Recommendation", back_populates="deal", cascade="all, delete-orphan")


class Interaction(Base):
    __tablename__ = "interactions"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(Integer, ForeignKey("deals.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    interaction_type = Column(String(60), nullable=False)
    interaction_date = Column(String(40), nullable=False)
    summary = Column(Text, nullable=False)
    raw_notes = Column(Text, default="")
    extracted_insights_json = Column(Text, default="{}")
    sentiment = Column(String(30), default="Neutral")
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    deal = relationship("Deal", back_populates="interactions")
    customer = relationship("Customer", back_populates="interactions")
    memories = relationship("DealMemory", back_populates="source_interaction", cascade="all, delete-orphan")


class DealMemory(Base):
    __tablename__ = "deal_memories"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(Integer, ForeignKey("deals.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True)
    source_interaction_id = Column(Integer, ForeignKey("interactions.id", ondelete="CASCADE"), nullable=True)
    memory_type = Column(String(50), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=False)
    tags = Column(String(255), default="")
    importance = Column(String(20), default="Medium")
    hindsight_synced = Column(Boolean, default=False)
    hindsight_bank_id = Column(String(120), default="")
    hindsight_error = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    deal = relationship("Deal", back_populates="memories")
    source_interaction = relationship("Interaction", back_populates="memories")


class Objection(Base):
    __tablename__ = "objections"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(Integer, ForeignKey("deals.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    interaction_id = Column(Integer, ForeignKey("interactions.id", ondelete="SET NULL"), nullable=True)
    category = Column(String(80), nullable=False, index=True)
    description = Column(Text, nullable=False)
    date_raised = Column(String(40), nullable=False)
    resolution_status = Column(String(40), default="Unresolved", index=True)
    previous_responses = Column(Text, default="")
    successful_approach = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    deal = relationship("Deal", back_populates="objections")
    customer = relationship("Customer", back_populates="objections")


class Stakeholder(Base):
    __tablename__ = "stakeholders"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="CASCADE"), nullable=True)
    deal_id = Column(Integer, ForeignKey("deals.id", ondelete="CASCADE"), nullable=True)
    name = Column(String(140), nullable=False)
    role = Column(String(120), default="")
    email = Column(String(180), default="")
    influence_level = Column(String(40), default="Medium")
    sentiment = Column(String(40), default="Neutral")
    concerns = Column(Text, default="")
    preferences = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utc_now)

    customer = relationship("Customer", back_populates="stakeholders")
    deal = relationship("Deal", back_populates="stakeholders")


class FollowUp(Base):
    __tablename__ = "followups"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(Integer, ForeignKey("deals.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(200), nullable=False)
    due_date = Column(String(40), nullable=False)
    status = Column(String(40), default="Pending")
    priority = Column(String(30), default="Medium")
    suggested_message = Column(Text, default="")
    notes = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utc_now)

    deal = relationship("Deal", back_populates="followups")
    customer = relationship("Customer", back_populates="followups")


class AIConversation(Base):
    __tablename__ = "ai_conversations"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(Integer, ForeignKey("deals.id", ondelete="SET NULL"), nullable=True)
    channel = Column(String(30), default="chat")  # chat | voice
    title = Column(String(200), default="Deal Intelligence Session")
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    messages = relationship("AIMessage", back_populates="conversation", cascade="all, delete-orphan")


class AIMessage(Base):
    __tablename__ = "ai_messages"

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(30), nullable=False)  # user | assistant
    content = Column(Text, nullable=False)
    mode = Column(String(30), default="demo")  # demo | openai | gemini
    channel = Column(String(30), default="chat")
    deal_id = Column(Integer, nullable=True)
    sources_json = Column(Text, default="[]")
    created_at = Column(DateTime(timezone=True), default=utc_now)

    conversation = relationship("AIConversation", back_populates="messages")


class Recommendation(Base):
    __tablename__ = "recommendations"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(Integer, ForeignKey("deals.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(80), default="Strategy")
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    rationale = Column(Text, default="")
    priority = Column(String(30), default="High")
    status = Column(String(30), default="Active")
    created_at = Column(DateTime(timezone=True), default=utc_now)

    deal = relationship("Deal", back_populates="recommendations")

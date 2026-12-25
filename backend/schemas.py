from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import re

Category = Literal["Billing", "Technical", "Delivery", "Returns", "Account", "General"]
Department = Literal["Finance", "Technical Support", "Logistics", "Returns", "Customer Success"]
Priority = Literal["Critical", "High", "Medium", "Low"]
Sentiment = Literal["Negative", "Neutral", "Positive"]

class TicketCreate(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    customer_email: str = Field(min_length=3, max_length=254)
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=5000)

    @field_validator("customer_name", "customer_email", "subject", "description", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("customer_email")
    @classmethod
    def email_valid(cls, value):
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value

class Analysis(BaseModel):
    category: Category
    sentiment: Sentiment
    priority: Priority
    department: Department
    summary: str = Field(min_length=1, max_length=1000)
    recommendation: str = Field(min_length=1, max_length=2000)
    response_draft: str = Field(min_length=1, max_length=3000)

    @model_validator(mode="after")
    def consistent_routing(self):
        expected = {"Billing": "Finance", "Technical": "Technical Support", "Delivery": "Logistics", "Returns": "Returns", "Account": "Technical Support", "General": "Customer Success"}
        if self.department != expected[self.category]:
            raise ValueError("Department must match the issue category")
        for field in ("summary", "recommendation", "response_draft"):
            if not getattr(self, field).strip():
                raise ValueError(f"{field} cannot be blank")
        return self

class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    action: str
    detail: str
    created_at: datetime

class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    customer_name: str
    customer_email: str
    subject: str
    description: str
    status: str
    category: Category
    sentiment: Sentiment
    priority: Priority
    department: Department
    summary: str
    recommendation: str
    response_draft: str
    intelligence_mode: str
    created_at: datetime
    updated_at: datetime
    activities: list[ActivityOut]

class TicketPage(BaseModel):
    items: list[TicketOut]
    total: int
    page: int
    page_size: int
    pages: int

class DraftUpdate(BaseModel):
    response_draft: str = Field(min_length=1, max_length=3000)

    @field_validator("response_draft")
    @classmethod
    def not_blank(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Draft cannot be empty")
        return value

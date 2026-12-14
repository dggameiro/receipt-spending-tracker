import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ItemCreate(BaseModel):
    product_name: str = Field(..., min_length=1, max_length=150)
    quantity: float = Field(..., gt=0)
    unit_price: float = Field(..., ge=0)
    category: str | None = Field(default=None, max_length=80)


class ReceiptCreate(BaseModel):
    store: str = Field(..., min_length=1, max_length=150)
    cnpj: str | None = Field(default=None, max_length=18)
    purchase_date: date
    access_key: str | None = Field(default=None, max_length=64)
    source: Literal["manual", "receipt", "cpf"] = "receipt"
    items: list[ItemCreate] = Field(..., min_length=1)


class UserCreate(BaseModel):
    email: str = Field(..., min_length=5, max_length=200)
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        email = value.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            raise ValueError("Invalid email format.")
        return email


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class ReceiptTextImport(BaseModel):
    text: str = Field(..., min_length=5, max_length=20000)
    source: Literal["receipt", "cpf"] = "receipt"
    access_key: str | None = Field(default=None, max_length=64)


class ReceiptKeyImport(BaseModel):
    key_or_url: str = Field(..., min_length=44, max_length=1000)
    store: str | None = Field(default=None, max_length=150)
    items: list[ItemCreate] | None = None
    simulate: bool = False


class ItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_name: str
    quantity: float
    unit_price: float
    total_price: float
    category: str


class PurchaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    store: str
    cnpj: str | None = None
    purchase_date: date
    access_key: str | None = None
    source: str
    total: float


class PurchaseDetailResponse(PurchaseResponse):
    items: list[ItemResponse]


class SpendingByCategory(BaseModel):
    category: str
    total_spent: float
    percentage: float
    item_count: int


class SpendingByStore(BaseModel):
    store: str
    total_spent: float
    purchase_count: int


class SpendingSummaryResponse(BaseModel):
    grand_total: float
    by_category: list[SpendingByCategory]
    by_store: list[SpendingByStore]


class StorePriceComparison(BaseModel):
    store: str
    avg_price: float
    min_price: float
    max_price: float
    occurrences: int


class ProductComparisonResponse(BaseModel):
    search_term: str
    cheapest_store: str | None
    results: list[StorePriceComparison]


class ClassificationRuleCreate(BaseModel):
    keyword: str = Field(..., min_length=2, max_length=100)
    category: str = Field(..., min_length=1, max_length=80)


class ClassificationRuleResponse(BaseModel):
    id: int
    keyword: str
    category: str


class ClassificationRulesResponse(BaseModel):
    custom: list[ClassificationRuleResponse]
    defaults: dict[str, list[str]]


class ItemCategoryUpdate(BaseModel):
    category: str = Field(..., min_length=1, max_length=80)
    save_rule: bool = False
    keyword: str | None = Field(default=None, min_length=2, max_length=100)

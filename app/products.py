from decimal import Decimal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import LoanProduct


class Terms(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    min_amount: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    max_amount: Decimal = Field(gt=0, le=1_000_000, decimal_places=2)
    min_months: int = Field(ge=1, le=60)
    max_months: int = Field(ge=1, le=60)
    annual_rate: Decimal = Field(gt=0, le=60, decimal_places=2)
    active: bool = True

    @model_validator(mode="after")
    def ranges(self):
        if self.min_amount > self.max_amount or self.min_months > self.max_months:
            raise ValueError("Minimum cannot exceed maximum")
        return self


class Update(Terms):
    version: int = Field(gt=0)


class Product(Update):
    id: int


def snapshot(db, product_id, version, amount, months):
    if product_id is None:
        if version is not None:
            raise HTTPException(422, "Product ID required")
        return None
    product = db.get(LoanProduct, product_id, with_for_update=True)
    if not product or not product.active or version != product.version:
        raise HTTPException(409, "Product unavailable or changed. Refresh and check terms.")
    if not (product.min_amount <= amount <= product.max_amount and
            product.min_months <= months <= product.max_months):
        raise HTTPException(422, "Amount or term outside product limits")
    return Product.model_validate(product).model_dump(mode="json")



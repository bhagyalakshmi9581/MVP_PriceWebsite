from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


def is_valid_gtin(value: str) -> bool:
    if len(value) not in {8, 12, 13, 14} or not value.isdigit():
        return False
    digits = [int(character) for character in value]
    check_digit = digits[-1]
    weighted_sum = sum(
        digit * (3 if (len(digits) - index) % 2 == 0 else 1)
        for index, digit in enumerate(digits[:-1])
    )
    return (10 - weighted_sum % 10) % 10 == check_digit


def require_https_url(value: str, field_name: str) -> str:
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError(f"{field_name} must be a valid HTTPS URL")
    return value


class FeedOffer(BaseModel):
    product_id: str = Field(alias="productId", min_length=1, max_length=200)
    product_name: str = Field(alias="productName", min_length=1, max_length=500)
    gtin: str = Field(min_length=8, max_length=14)
    retailer: str = Field(min_length=1, max_length=100)
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    currency: Literal["SEK"]
    availability: str = Field(min_length=1, max_length=255)
    product_url: str = Field(alias="productUrl", min_length=1)
    checked_at: datetime = Field(alias="checkedAt")
    product_description: str | None = Field(default=None, alias="productDescription", max_length=5000)
    image_url: str | None = Field(default=None, alias="imageUrl")
    shipping_price: Decimal | None = Field(
        default=None, alias="shippingPrice", ge=0, max_digits=12, decimal_places=2
    )

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    @field_validator("gtin")
    @classmethod
    def validate_gtin(cls, value: str) -> str:
        if not is_valid_gtin(value):
            raise ValueError("gtin must be a valid 8, 12, 13, or 14 digit GTIN")
        return value

    @field_validator("product_url")
    @classmethod
    def validate_product_url(cls, value: str) -> str:
        return require_https_url(value, "productUrl")

    @field_validator("image_url")
    @classmethod
    def validate_image_url(cls, value: str | None) -> str | None:
        if value is not None:
            return require_https_url(value, "imageUrl")
        return value

    @field_validator("availability")
    @classmethod
    def validate_availability(cls, value: str) -> str:
        prefix = "https://schema.org/"
        if not value.startswith(prefix) or not value.removeprefix(prefix).isalnum():
            raise ValueError("availability must be a plain Schema.org HTTPS URL")
        return value

    @field_validator("checked_at")
    @classmethod
    def validate_checked_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("checkedAt must include a timezone")
        if value > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("checkedAt cannot be in the future")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_shipping_price(self) -> "FeedOffer":
        if self.shipping_price is not None and self.shipping_price < 0:
            raise ValueError("shippingPrice must be zero or greater")
        return self


class OfferView(BaseModel):
    id: str
    product_id: str
    product_name: str
    retailer: str
    price: Decimal
    shipping_price: Decimal | None
    currency: str
    availability: str
    product_url: str
    checked_at: datetime
    imported_at: datetime
    in_stock: bool


class ProductView(BaseModel):
    gtin: str
    name: str
    description: str | None
    image_url: str | None
    lowest_price: Decimal | None
    currency: str
    offers: list[OfferView]


class ProductSearchResponse(BaseModel):
    query: str
    results: list[ProductView]


class CatalogSummary(BaseModel):
    product_count: int
    offer_count: int
    last_imported_at: datetime | None


class CartCreateResponse(BaseModel):
    cart_id: str
    status: str


class CartItemAdd(BaseModel):
    retailer: str = Field(min_length=1, max_length=100)
    product_id: str = Field(min_length=1, max_length=200)
    quantity: int = Field(default=1, ge=1, le=99)


class CartItemUpdate(BaseModel):
    quantity: int = Field(ge=1, le=99)


class CartItemView(BaseModel):
    item_id: str
    gtin: str
    product_name: str
    retailer: str
    product_id: str
    product_url: str
    unit_price: Decimal
    currency: str
    quantity: int
    line_total: Decimal


class CartView(BaseModel):
    cart_id: str
    status: str
    currency: str
    total: Decimal
    items: list[CartItemView]


class OrderCreate(BaseModel):
    cart_id: str
    customer_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=50)
    address_line1: str = Field(min_length=1, max_length=300)
    address_line2: str | None = Field(default=None, max_length=300)
    city: str = Field(min_length=1, max_length=150)
    postal_code: str = Field(min_length=1, max_length=30)
    country: Literal["SE"] = "SE"


class OrderResponse(BaseModel):
    order_id: str
    status: str
    total: Decimal
    currency: str
    created_at: datetime
    message: str


class OrderStatusResponse(BaseModel):
    order_id: str
    status: str
    total: Decimal
    currency: str
    created_at: datetime


class FeedbackCreate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = Field(default=None, max_length=320)
    message: str = Field(min_length=1, max_length=2000)

    model_config = ConfigDict(str_strip_whitespace=True)

    @field_validator("name", "email", mode="before")
    @classmethod
    def blank_optional_fields_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value


class FeedbackResponse(BaseModel):
    feedback_id: str
    status: Literal["received"]
    created_at: datetime
    message: str

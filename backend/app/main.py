import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import get_session
from app.models import Cart, CartItem, Feedback, Offer, OrderItem, OrderRequest, Product, utc_now
from app.schemas import (
    CartCreateResponse,
    CartItemAdd,
    CartItemUpdate,
    CartItemView,
    CartView,
    CatalogSummary,
    FeedbackCreate,
    FeedbackResponse,
    OrderCreate,
    OrderResponse,
    OrderStatusResponse,
    OfferView,
    ProductSearchResponse,
    ProductView,
)

IN_STOCK_VALUES = {"InStock", "LimitedAvailability", "OnlineOnly"}
OPENAPI_URL = "/openapi.json"
logger = logging.getLogger(__name__)
ORDER_MESSAGE = (
    "Your request was received. No payment has been taken and retailer fulfillment "
    "has not been arranged."
)

app = FastAPI(
    title="LowestPriceSweden API",
    version="v1",
    description="API for comparing product prices across Swedish retailers.",
    openapi_url=OPENAPI_URL,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_tags=[
        {"name": "System", "description": "Health and catalog status endpoints."},
        {"name": "Catalog", "description": "Search products and compare retailer offers."},
        {"name": "Carts", "description": "Create and manage guest shopping carts."},
        {
            "name": "Orders",
            "description": "Create and check pending order requests; no payment or fulfillment is handled.",
        },
        {"name": "Feedback", "description": "Submit feedback about the website."},
    ],
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


def _availability_code(value: str) -> str:
    return value.rsplit("/", 1)[-1]


def _is_in_stock(offer: Offer) -> bool:
    return _availability_code(offer.availability) in IN_STOCK_VALUES


def _offer_view(offer: Offer) -> OfferView:
    return OfferView(
        id=offer.id,
        product_id=offer.product_id,
        product_name=offer.product_name,
        retailer=offer.retailer,
        price=offer.price,
        shipping_price=offer.shipping_price,
        currency=offer.currency,
        availability=offer.availability,
        product_url=offer.product_url,
        checked_at=offer.checked_at,
        imported_at=offer.imported_at,
        in_stock=_is_in_stock(offer),
    )


def _product_view(product: Product) -> ProductView:
    offers = sorted(
        product.offers,
        key=lambda item: (not _is_in_stock(item), item.price, item.retailer.casefold()),
    )
    stocked_prices = [offer.price for offer in offers if _is_in_stock(offer)]
    return ProductView(
        gtin=product.gtin,
        name=product.name,
        description=product.description,
        image_url=product.image_url,
        lowest_price=min(stocked_prices) if stocked_prices else None,
        currency=offers[0].currency if offers else "SEK",
        offers=[_offer_view(offer) for offer in offers],
    )


def _load_cart(session: Session, cart_id: str) -> Cart:
    cart = session.scalar(
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.offer).selectinload(Offer.product))
        .where(Cart.id == cart_id)
        .execution_options(populate_existing=True)
    )
    if cart is None:
        raise HTTPException(status_code=404, detail="Cart not found")
    return cart


def _cart_view(cart: Cart) -> CartView:
    items: list[CartItemView] = []
    total = Decimal("0.00")
    for item in cart.items:
        offer = item.offer
        line_total = offer.price * item.quantity
        total += line_total
        items.append(
            CartItemView(
                item_id=item.id,
                gtin=offer.gtin,
                product_name=offer.product_name,
                retailer=offer.retailer,
                product_id=offer.product_id,
                product_url=offer.product_url,
                unit_price=offer.price,
                currency=offer.currency,
                quantity=item.quantity,
                line_total=line_total,
            )
        )
    return CartView(
        cart_id=cart.id,
        status=cart.status,
        currency="SEK",
        total=total,
        items=items,
    )


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@app.get(
    "/api/v1/healthz",
    tags=["System"],
    summary="Check API health",
    description="Returns a simple status response when the API is reachable.",
)
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get(
    "/api/v1/catalog/summary",
    response_model=CatalogSummary,
    tags=["System"],
    summary="Get catalog summary",
    description="Returns the number of products and offers plus the latest offer import time.",
)
def catalog_summary(session: Session = Depends(get_session)) -> CatalogSummary:
    product_count = session.scalar(select(func.count(func.distinct(Offer.gtin)))) or 0
    offer_count = session.scalar(select(func.count(Offer.id))) or 0
    last_imported_at = session.scalar(select(func.max(Offer.imported_at)))
    return CatalogSummary(
        product_count=product_count,
        offer_count=offer_count,
        last_imported_at=last_imported_at,
    )


@app.get(
    "/api/v1/products",
    response_model=ProductSearchResponse,
    tags=["Catalog"],
    summary="Search products and compare offers",
    description=(
        "Searches by GTIN, product name or description, retailer, or retailer product ID. "
        "Results include retailer offers, with in-stock lower-priced offers first."
    ),
)
def search_products(
    q: str = Query(default="", max_length=200),
    limit: int = Query(default=30, ge=1, le=100),
    session: Session = Depends(get_session),
) -> ProductSearchResponse:
    statement = (
        select(Product)
        .options(selectinload(Product.offers))
        .where(Product.offers.any())
    )
    search_term = q.strip()
    if search_term:
        pattern = f"%{search_term}%"
        statement = statement.where(
            or_(
                Product.gtin.ilike(pattern),
                Product.name.ilike(pattern),
                Product.description.ilike(pattern),
                Product.offers.any(Offer.retailer.ilike(pattern)),
                Product.offers.any(Offer.product_id.ilike(pattern)),
                Product.offers.any(Offer.product_name.ilike(pattern)),
            )
        )
    products = list(session.scalars(statement))
    products.sort(
        key=lambda product: (
            min(
                (
                    offer.price
                    for offer in product.offers
                    if _is_in_stock(offer)
                ),
                default=Decimal("Infinity"),
            ),
            product.name.casefold(),
        )
    )
    return ProductSearchResponse(
        query=search_term,
        results=[_product_view(product) for product in products[:limit]],
    )


@app.get(
    "/api/v1/products/{gtin}",
    response_model=ProductView,
    tags=["Catalog"],
    summary="Get product details and offers",
    description="Returns a product grouped by GTIN with its retailer offers and lowest in-stock price.",
)
def get_product(gtin: str, session: Session = Depends(get_session)) -> ProductView:
    product = session.scalar(
        select(Product)
        .options(selectinload(Product.offers))
        .where(Product.gtin == gtin)
    )
    if product is None or not product.offers:
        raise HTTPException(status_code=404, detail="Product not found")
    return _product_view(product)


@app.post(
    "/api/v1/carts",
    response_model=CartCreateResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Carts"],
    summary="Create an empty guest cart",
    description="Creates a cart for the current shopping session without requiring an account.",
)
def create_cart(session: Session = Depends(get_session)) -> CartCreateResponse:
    cart = Cart(id=str(uuid4()), status="active")
    session.add(cart)
    session.commit()
    return CartCreateResponse(cart_id=cart.id, status=cart.status)


@app.get(
    "/api/v1/carts/{cart_id}",
    response_model=CartView,
    tags=["Carts"],
    summary="Get cart contents",
    description="Returns the cart items and subtotal; shipping is not included in the subtotal.",
)
def get_cart(cart_id: str, session: Session = Depends(get_session)) -> CartView:
    return _cart_view(_load_cart(session, cart_id))


@app.post(
    "/api/v1/carts/{cart_id}/items",
    response_model=CartView,
    tags=["Carts"],
    summary="Add an offer to a cart",
    description="Adds an in-stock retailer offer to an active cart and returns the updated cart.",
)
def add_cart_item(
    cart_id: str,
    request: CartItemAdd,
    session: Session = Depends(get_session),
) -> CartView:
    cart = _load_cart(session, cart_id)
    if cart.status != "active":
        raise HTTPException(status_code=409, detail="This cart has already been submitted")
    offer = session.scalar(
        select(Offer)
        .options(selectinload(Offer.product))
        .where(
            Offer.retailer == request.retailer,
            Offer.product_id == request.product_id,
        )
    )
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    if not _is_in_stock(offer):
        raise HTTPException(status_code=409, detail="This offer is not currently in stock")
    item = session.scalar(
        select(CartItem).where(CartItem.cart_id == cart.id, CartItem.offer_id == offer.id)
    )
    if item is None:
        item = CartItem(
            id=str(uuid4()),
            cart_id=cart.id,
            offer_id=offer.id,
            quantity=request.quantity,
        )
        session.add(item)
    elif item.quantity + request.quantity > 99:
        raise HTTPException(status_code=422, detail="Maximum quantity per offer is 99")
    else:
        item.quantity += request.quantity
    cart.updated_at = utc_now()
    session.commit()
    return _cart_view(_load_cart(session, cart_id))


@app.patch(
    "/api/v1/carts/{cart_id}/items/{item_id}",
    response_model=CartView,
    tags=["Carts"],
    summary="Update a cart item quantity",
    description="Sets the quantity for an item in an active cart and returns the updated cart.",
)
def update_cart_item(
    cart_id: str,
    item_id: str,
    request: CartItemUpdate,
    session: Session = Depends(get_session),
) -> CartView:
    cart = _load_cart(session, cart_id)
    if cart.status != "active":
        raise HTTPException(status_code=409, detail="This cart has already been submitted")
    item = session.scalar(
        select(CartItem).where(CartItem.id == item_id, CartItem.cart_id == cart_id)
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Cart item not found")
    item.quantity = request.quantity
    cart.updated_at = utc_now()
    session.commit()
    return _cart_view(_load_cart(session, cart_id))


@app.delete(
    "/api/v1/carts/{cart_id}/items/{item_id}",
    response_model=CartView,
    tags=["Carts"],
    summary="Remove an item from a cart",
    description="Removes an item from an active cart and returns the updated cart.",
)
def remove_cart_item(
    cart_id: str,
    item_id: str,
    session: Session = Depends(get_session),
) -> CartView:
    cart = _load_cart(session, cart_id)
    if cart.status != "active":
        raise HTTPException(status_code=409, detail="This cart has already been submitted")
    item = session.scalar(
        select(CartItem).where(CartItem.id == item_id, CartItem.cart_id == cart_id)
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Cart item not found")
    session.delete(item)
    cart.updated_at = utc_now()
    session.commit()
    return _cart_view(_load_cart(session, cart_id))


@app.post(
    "/api/v1/orders",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Orders"],
    summary="Submit a pending order request",
    description=(
        "Validates the cart and offer freshness, then creates a pending_review request. "
        "No payment is taken and retailer fulfillment is not arranged."
    ),
)
def create_order_request(
    request: OrderCreate,
    session: Session = Depends(get_session),
) -> OrderResponse:
    cart = _load_cart(session, request.cart_id)
    if cart.status != "active":
        raise HTTPException(status_code=409, detail="This cart has already been submitted")
    if not cart.items:
        raise HTTPException(status_code=422, detail="Cannot submit an empty cart")

    now = datetime.now(timezone.utc)
    oldest_allowed = now - timedelta(hours=settings.offer_max_age_hours)
    for item in cart.items:
        offer = item.offer
        if not _is_in_stock(offer):
            raise HTTPException(
                status_code=409,
                detail=f"The {offer.retailer} offer for {offer.product_name} is no longer in stock",
            )
        if _as_utc(offer.checked_at) < oldest_allowed:
            raise HTTPException(
                status_code=409,
                detail=f"The {offer.retailer} price for {offer.product_name} is stale; refresh the feed",
            )

    total = sum(
        (item.offer.price * item.quantity for item in cart.items),
        start=Decimal("0.00"),
    )
    order = OrderRequest(
        id=str(uuid4()),
        cart_id=cart.id,
        status="pending_review",
        customer_name=request.customer_name,
        email=str(request.email),
        phone=request.phone,
        address_line1=request.address_line1,
        address_line2=request.address_line2,
        city=request.city,
        postal_code=request.postal_code,
        country=request.country,
        total=total,
        currency="SEK",
        created_at=now,
    )
    for item in cart.items:
        offer = item.offer
        order.items.append(
            OrderItem(
                id=str(uuid4()),
                gtin=offer.gtin,
                product_name=offer.product_name,
                retailer=offer.retailer,
                product_id=offer.product_id,
                product_url=offer.product_url,
                unit_price=offer.price,
                currency=offer.currency,
                quantity=item.quantity,
            )
        )
    cart.status = "submitted"
    cart.updated_at = now
    session.add(order)
    session.commit()
    return OrderResponse(
        order_id=order.id,
        status=order.status,
        total=order.total,
        currency=order.currency,
        created_at=order.created_at,
        message=ORDER_MESSAGE,
    )


@app.get(
    "/api/v1/orders/{order_id}",
    response_model=OrderStatusResponse,
    tags=["Orders"],
    summary="Get order request status",
    description="Returns the current status and subtotal for a previously submitted request.",
)
def get_order_status(
    order_id: str,
    session: Session = Depends(get_session),
) -> OrderStatusResponse:
    order = session.get(OrderRequest, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order request not found")
    return OrderStatusResponse(
        order_id=order.id,
        status=order.status,
        total=order.total,
        currency=order.currency,
        created_at=order.created_at,
    )


@app.post(
    "/api/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Feedback"],
    summary="Submit website feedback",
    description=(
        "Stores feedback for review. Name and email are optional; submitted contact details "
        "are stored with the feedback."
    ),
)
def create_feedback(
    request: FeedbackCreate,
    session: Session = Depends(get_session),
) -> FeedbackResponse:
    feedback = Feedback(
        name=request.name,
        email=str(request.email) if request.email is not None else None,
        message=request.message,
        created_at=utc_now(),
    )
    try:
        session.add(feedback)
        session.commit()
    except SQLAlchemyError as error:
        session.rollback()
        logger.error("Could not save website feedback (%s)", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save feedback right now.",
        ) from None

    return FeedbackResponse(
        feedback_id=feedback.id,
        status="received",
        created_at=feedback.created_at,
        message="Thank you. Your feedback has been received.",
    )


@app.get("/swagger", include_in_schema=False)
def swagger_ui() -> HTMLResponse:
    return get_swagger_ui_html(
        openapi_url=OPENAPI_URL,
        title=f"{app.title} - Swagger UI",
    )


@app.get("/swagger.json", include_in_schema=False)
def swagger_json() -> JSONResponse:
    return JSONResponse(content=app.openapi())

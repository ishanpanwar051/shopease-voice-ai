"""Tenant-isolated Phase 2 CRM, Orders, Shipments, Products, Reviews & Returns APIs."""

import json
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.database import get_db, get_read_db
from app.db.models import Customer, Order, Product, Shipment
from app.services import business_service
from app.services.auth_service import (
    TenantContext,
    get_current_tenant_context,
    get_read_tenant_context,
    require_permissions,
)

router = APIRouter(tags=["CRM & E-Commerce"])


class CreateCustomerRequest(BaseModel):
    """Payload to create a CRM customer record."""

    name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., pattern=r"^\+[1-9]\d{6,14}$")
    email: str = Field(default="", max_length=160)
    preferred_language: str = Field(default="en-IN", pattern=r"^(en-IN|hi-IN)$")
    marketing_opt_out: bool = Field(default=False)
    notes: str = Field(default="", max_length=1000)


class CreateOrderRequest(BaseModel):
    """Payload to place a new tenant order from existing catalog inventory."""

    customer_id: int = Field(..., ge=1)
    product_id: int = Field(..., ge=1)
    quantity: int = Field(default=1, ge=1, le=50)
    shipping_address: str = Field(..., min_length=5, max_length=300)
    delivery_date: str = Field(default="", max_length=32)
    courier_name: str = Field(default="BlueDart Express", max_length=80)
    expedited_available: bool = Field(default=False)


class CreateProductRequest(BaseModel):
    """Payload to add a product SKU to the store catalog."""

    sku: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=160)
    category: str = Field(..., min_length=2, max_length=80)
    price: float = Field(..., gt=0)
    stock_qty: int = Field(default=25, ge=0)
    description: str = Field(default="", max_length=2000)
    specifications: dict[str, str] = Field(default_factory=dict)
    return_window_days: int = Field(default=7, ge=0, le=90)
    warranty_info: str = Field(default="1 Year Manufacturer Warranty", max_length=200)


class CreateReviewRequest(BaseModel):
    """Payload to record a customer product review."""

    customer_name: str = Field(..., min_length=2, max_length=120)
    rating: int = Field(..., ge=1, le=5)
    title: str = Field(default="", max_length=160)
    comment: str = Field(..., min_length=3, max_length=1500)
    reported_issue: str = Field(default="", max_length=200)
    verified_purchase: bool = Field(default=True)


class CreateReturnRequestPayload(BaseModel):
    """Payload to validate eligibility and create a return/refund request."""

    order_number: str = Field(..., min_length=3, max_length=40)
    reason: str = Field(..., min_length=3, max_length=500)


def _serialize_shipment(s: Shipment) -> dict[str, object]:
    return {
        "id": s.id,
        "tracking_number": s.tracking_number,
        "order_number": s.order.order_number if s.order else "",
        "customer_name": s.order.customer.name if s.order and s.order.customer else "",
        "courier_name": s.courier_name,
        "status": s.status,
        "current_location": s.current_location,
        "last_location_at": s.last_location_at.isoformat() if s.last_location_at else None,
        "estimated_delivery_date": s.estimated_delivery_date,
        "is_delayed": s.is_delayed,
        "delay_reason": s.delay_reason,
        "expedited_available": s.expedited_available,
        "expedited_requested": s.expedited_requested,
        "expedited_fee": s.expedited_fee,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


@router.get("/customers")
async def list_customers(
    q: str = Query(default=""),
    language: str = Query(default=""),
    opt_out: bool | None = Query(default=None),
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> list[dict[str, object]]:
    """List and filter tenant-scoped ShopEase CRM customers."""
    customers = await business_service.search_customers(
        db, tenant_id=ctx.tenant_id, q=q, language=language, opt_out=opt_out
    )
    return [
        {
            "id": c.id,
            "external_customer_id": c.external_customer_id,
            "name": c.name,
            "phone": c.phone,
            "email": c.email,
            "preferred_language": c.preferred_language,
            "marketing_opt_out": c.marketing_opt_out,
            "order_count": len(c.orders),
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in customers
    ]


@router.post("/customers", status_code=201)
async def create_customer(
    payload: CreateCustomerRequest,
    ctx: TenantContext = Depends(require_permissions("crm:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Create a new CRM customer inside the caller's tenant."""
    ok, msg, cust = await business_service.create_customer(
        db,
        tenant_id=ctx.tenant_id,
        name=payload.name,
        phone=payload.phone,
        email=payload.email,
        preferred_language=payload.preferred_language,
        marketing_opt_out=payload.marketing_opt_out,
        notes=payload.notes,
        actor_name=ctx.user.username,
    )
    if not ok or cust is None:
        raise HTTPException(status_code=400, detail=msg)
    return {
        "message": msg,
        "id": cust.id,
        "external_customer_id": cust.external_customer_id,
        "name": cust.name,
        "phone": cust.phone,
        "email": cust.email,
        "preferred_language": cust.preferred_language,
    }


@router.get("/customers/{customer_id}")
async def get_customer_detail(
    customer_id: int,
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Fetch complete CRM history (orders, calls, tickets, refunds) for a customer."""
    detail = await business_service.get_customer_detail(
        db, customer_id=customer_id, tenant_id=ctx.tenant_id
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Customer not found.")
    return detail


@router.get("/orders")
async def list_orders(
    q: str = Query(default=""),
    status: str = Query(default=""),
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> list[dict[str, object]]:
    """List tenant-scoped orders with customer & shipment summary."""
    stmt = (
        select(Order)
        .options(selectinload(Order.customer), selectinload(Order.shipment))
        .where(Order.tenant_id == ctx.tenant_id)
    )
    if status.strip():
        stmt = stmt.where(Order.status == status.strip())
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.join(Customer, Order.customer_id == Customer.id).where(
            or_(
                Order.order_number.ilike(like),
                Order.items_summary.ilike(like),
                Customer.name.ilike(like),
                Customer.phone.ilike(like),
            )
        )
    result = await db.execute(stmt.order_by(Order.created_at.desc(), Order.id.desc()))
    orders = list(result.scalars().all())
    return [
        {
            "id": o.id,
            "order_number": o.order_number,
            "customer_id": o.customer_id,
            "customer_name": o.customer.name if o.customer else "",
            "customer_phone": o.customer.phone if o.customer else "",
            "status": o.status,
            "payment_status": o.payment_status,
            "total_amount": o.total_amount,
            "items_summary": o.items_summary,
            "delivery_date": o.delivery_date,
            "delivery_slot": o.delivery_slot,
            "shipping_address": o.shipping_address,
            "tracking_number": o.shipment.tracking_number if o.shipment else "",
            "courier_name": o.shipment.courier_name if o.shipment else "",
            "is_delayed": o.shipment.is_delayed if o.shipment else False,
            "expedited_available": o.shipment.expedited_available if o.shipment else False,
        }
        for o in orders
    ]


@router.post("/orders", status_code=201)
async def create_order(
    payload: CreateOrderRequest,
    ctx: TenantContext = Depends(require_permissions("orders:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Create a real order with line item and courier shipment record."""
    ok, msg, order = await business_service.create_order_for_customer(
        db,
        tenant_id=ctx.tenant_id,
        customer_id=payload.customer_id,
        product_id=payload.product_id,
        quantity=payload.quantity,
        shipping_address=payload.shipping_address,
        delivery_date=payload.delivery_date,
        courier_name=payload.courier_name,
        expedited_available=payload.expedited_available,
        actor_name=ctx.user.username,
    )
    if not ok or order is None:
        raise HTTPException(status_code=400, detail=msg)
    return {"message": msg, "order_number": order.order_number, "total_amount": order.total_amount}


@router.get("/orders/{order_number}")
async def get_order_detail(
    order_number: str,
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Return complete tenant-scoped Order details, items, customer, and shipment tracking."""
    order = await business_service.get_order_by_number(db, order_number, tenant_id=ctx.tenant_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return {
        "id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "payment_status": order.payment_status,
        "total_amount": order.total_amount,
        "items_summary": order.items_summary,
        "delivery_date": order.delivery_date,
        "delivery_slot": order.delivery_slot,
        "shipping_address": order.shipping_address,
        "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "customer": {
            "id": order.customer.id,
            "name": order.customer.name,
            "phone": order.customer.phone,
            "email": order.customer.email,
        }
        if order.customer
        else None,
        "items": [
            {
                "id": it.id,
                "product_id": it.product_id,
                "product_name": it.product_name,
                "quantity": it.quantity,
                "unit_price": it.unit_price,
            }
            for it in order.items
        ],
        "shipment": {
            "tracking_number": order.shipment.tracking_number,
            "courier_name": order.shipment.courier_name,
            "status": order.shipment.status,
            "current_location": order.shipment.current_location,
            "last_location_at": (
                order.shipment.last_location_at.isoformat() if order.shipment.last_location_at else None
            ),
            "estimated_delivery_date": order.shipment.estimated_delivery_date,
            "is_delayed": order.shipment.is_delayed,
            "delay_reason": order.shipment.delay_reason,
            "expedited_available": order.shipment.expedited_available,
            "expedited_requested": order.shipment.expedited_requested,
            "expedited_fee": order.shipment.expedited_fee,
        }
        if order.shipment
        else None,
    }


@router.get("/shipments")
async def list_shipments(
    delayed_only: bool = Query(default=False),
    status: str = Query(default=""),
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> list[dict[str, object]]:
    """List tenant-scoped shipments for delivery & delay monitoring."""
    shipments = await business_service.list_shipments(
        db, tenant_id=ctx.tenant_id, delayed_only=delayed_only, status=status
    )
    return [_serialize_shipment(s) for s in shipments]


@router.get("/shipments/{tracking_or_order}")
async def get_shipment(
    tracking_or_order: str,
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Fetch verified courier tracking snapshot by tracking or order number."""
    shipment = await business_service.get_shipment_by_tracking(
        db, tracking_or_order, tenant_id=ctx.tenant_id
    )
    if shipment is None:
        raise HTTPException(
            status_code=404,
            detail=f"No verified courier tracking found for '{tracking_or_order}'.",
        )
    return _serialize_shipment(shipment)


@router.post("/shipments/{order_number}/expedite")
async def request_expedited_delivery(
    order_number: str,
    ctx: TenantContext = Depends(require_permissions("orders:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Request faster delivery ONLY if courier/merchant confirms expedited_available."""
    ok, msg, shipment = await business_service.request_expedited_delivery(
        db, order_number=order_number, tenant_id=ctx.tenant_id, actor_name=ctx.user.username
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {
        "message": msg,
        "order_number": order_number.upper(),
        "tracking_number": shipment.tracking_number if shipment else "",
        "estimated_delivery_date": shipment.estimated_delivery_date if shipment else "",
        "expedited_requested": shipment.expedited_requested if shipment else False,
    }


@router.get("/products")
async def list_products(
    q: str = Query(default=""),
    category: str = Query(default=""),
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> list[dict[str, object]]:
    """List and search tenant-scoped product catalog with ratings & warranty info."""
    products = await business_service.search_products(db, q, tenant_id=ctx.tenant_id)
    if category.strip():
        cat = category.strip().lower()
        products = [p for p in products if p.category.lower() == cat]
    return [
        {
            "id": p.id,
            "sku": p.sku,
            "name": p.name,
            "category": p.category,
            "price": p.price,
            "stock_qty": p.stock_qty,
            "return_window_days": p.return_window_days,
            "warranty_info": p.warranty_info,
            "avg_rating": p.avg_rating,
            "review_count": p.review_count,
            "description": p.description,
        }
        for p in products
    ]


@router.post("/products", status_code=201)
async def create_product(
    payload: CreateProductRequest,
    ctx: TenantContext = Depends(require_permissions("orders:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Create a product SKU in the tenant store."""
    ok, msg, product = await business_service.create_product(
        db,
        tenant_id=ctx.tenant_id,
        sku=payload.sku,
        name=payload.name,
        category=payload.category,
        price=payload.price,
        stock_qty=payload.stock_qty,
        description=payload.description,
        specifications_json=json.dumps(payload.specifications),
        return_window_days=payload.return_window_days,
        warranty_info=payload.warranty_info,
        actor_name=ctx.user.username,
    )
    if not ok or product is None:
        raise HTTPException(status_code=400, detail=msg)
    return {"message": msg, "id": product.id, "sku": product.sku, "name": product.name}


@router.get("/products/{product_id}")
async def get_product_detail(
    product_id: int,
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Return product specifications, warranty, return window, and verified customer reviews."""
    res = await db.execute(
        select(Product)
        .options(selectinload(Product.reviews))
        .where(Product.id == product_id, Product.tenant_id == ctx.tenant_id)
    )
    p = res.scalar_one_or_none()
    if p is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    try:
        specs = json.loads(p.specifications_json or "{}")
    except json.JSONDecodeError:
        specs = {}
    return {
        "id": p.id,
        "sku": p.sku,
        "name": p.name,
        "category": p.category,
        "price": p.price,
        "stock_qty": p.stock_qty,
        "description": p.description,
        "specifications": specs,
        "return_window_days": p.return_window_days,
        "warranty_info": p.warranty_info,
        "avg_rating": p.avg_rating,
        "review_count": p.review_count,
        "reviews": [
            {
                "id": r.id,
                "customer_name": r.customer_name,
                "rating": r.rating,
                "title": r.title,
                "comment": r.comment,
                "reported_issue": r.reported_issue,
                "verified_purchase": r.verified_purchase,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in sorted(p.reviews, key=lambda x: x.id, reverse=True)
        ],
    }


@router.post("/products/{product_id}/reviews", status_code=201)
async def add_product_review(
    product_id: int,
    payload: CreateReviewRequest,
    ctx: TenantContext = Depends(require_permissions("orders:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Attach a customer review and update rating statistics."""
    ok, msg, review = await business_service.add_product_review(
        db,
        tenant_id=ctx.tenant_id,
        product_id=product_id,
        customer_name=payload.customer_name,
        rating=payload.rating,
        comment=payload.comment,
        title=payload.title,
        reported_issue=payload.reported_issue,
        verified_purchase=payload.verified_purchase,
    )
    if not ok or review is None:
        raise HTTPException(status_code=404, detail=msg)
    return {"message": msg, "review_id": review.id, "rating": review.rating}


@router.get("/returns")
async def list_returns(
    status: str = Query(default=""),
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> list[dict[str, object]]:
    """List tenant-scoped return requests and eligibility statuses."""
    return await business_service.list_returns(db, tenant_id=ctx.tenant_id, status=status)


@router.post("/returns", status_code=201)
async def create_return(
    payload: CreateReturnRequestPayload,
    ctx: TenantContext = Depends(require_permissions("orders:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Validate order eligibility and create an authorized return + refund workflow."""
    ok, msg, refund = await business_service.create_refund_request(
        db,
        order_number=payload.order_number,
        reason=payload.reason,
        call_sid="",
        tenant_id=ctx.tenant_id,
    )
    if not ok or refund is None:
        raise HTTPException(status_code=400, detail=msg)
    return {
        "message": msg,
        "refund_id": refund.id,
        "return_request_id": refund.return_request_id,
        "status": refund.status,
        "requires_human_approval": refund.requires_human_approval,
    }

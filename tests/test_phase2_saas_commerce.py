"""Phase 2 SaaS tests: CRM, Orders, Shipments/Expedited, Products/Reviews, Returns & Tenant Isolation."""

import pytest


async def _signup_headers(client, slug: str, username: str) -> dict[str, str]:
    res = await client.post(
        "/auth/signup",
        json={
            "business_name": f"{slug.title()} Store",
            "tenant_slug": slug,
            "full_name": f"{username} Owner",
            "username": username,
            "email": f"{username}@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert res.status_code == 201, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_phase2_crm_orders_shipments_products_and_returns(client):
    """End-to-end Phase 2 CRM + Order + Expedited Confirmation + Review + Return flow."""
    hdr = await _signup_headers(client, "phase2-retail", "owner_p2")

    # 1. Create customer & verify CRM filter/detail
    c_res = await client.post(
        "/api/customers",
        headers=hdr,
        json={
            "name": "Meera Nair",
            "phone": "+919820011223",
            "email": "meera@example.com",
            "preferred_language": "hi-IN",
            "marketing_opt_out": False,
        },
    )
    assert c_res.status_code == 201, c_res.text
    cust_id = c_res.json()["id"]

    # Duplicate phone in same tenant rejected
    dup_res = await client.post(
        "/api/customers",
        headers=hdr,
        json={"name": "Meera Dup", "phone": "+919820011223"},
    )
    assert dup_res.status_code == 400

    # 2. Create product & publish verified review
    p_res = await client.post(
        "/api/products",
        headers=hdr,
        json={
            "sku": "SKU-P2-100",
            "name": "Studio ANC Over-Ear Headphones",
            "category": "Audio",
            "price": 1599.0,
            "stock_qty": 15,
            "specifications": {"Driver": "40mm", "Battery": "35 hours"},
            "return_window_days": 7,
            "warranty_info": "2 Year Official Warranty",
        },
    )
    assert p_res.status_code == 201, p_res.text
    prod_id = p_res.json()["id"]

    rev_res = await client.post(
        f"/api/products/{prod_id}/reviews",
        headers=hdr,
        json={
            "customer_name": "Meera Nair",
            "rating": 5,
            "title": "Solid build & clear voice",
            "comment": "ANC works smoothly on calls.",
        },
    )
    assert rev_res.status_code == 201
    prod_detail = await client.get(f"/api/products/{prod_id}", headers=hdr)
    assert prod_detail.status_code == 200
    assert prod_detail.json()["avg_rating"] == 5.0
    assert prod_detail.json()["review_count"] == 1
    assert prod_detail.json()["specifications"]["Driver"] == "40mm"

    # 3a. Create order WITHOUT expedited availability and verify refusal
    o_std = await client.post(
        "/api/orders",
        headers=hdr,
        json={
            "customer_id": cust_id,
            "product_id": prod_id,
            "quantity": 1,
            "shipping_address": "12 Park Street, Kolkata",
            "expedited_available": False,
        },
    )
    assert o_std.status_code == 201, o_std.text
    std_num = o_std.json()["order_number"]

    exp_fail = await client.post(f"/api/shipments/{std_num}/expedite", headers=hdr)
    assert exp_fail.status_code == 400

    # 3b. Create order WITH courier expedited support and confirm upgrade
    o_exp = await client.post(
        "/api/orders",
        headers=hdr,
        json={
            "customer_id": cust_id,
            "product_id": prod_id,
            "quantity": 1,
            "shipping_address": "12 Park Street, Kolkata",
            "expedited_available": True,
        },
    )
    assert o_exp.status_code == 201
    exp_num = o_exp.json()["order_number"]

    exp_ok = await client.post(f"/api/shipments/{exp_num}/expedite", headers=hdr)
    assert exp_ok.status_code == 200, exp_ok.text
    assert exp_ok.json()["expedited_requested"] is True

    # Lookup shipment by order number
    trk_res = await client.get(f"/api/shipments/{exp_num}", headers=hdr)
    assert trk_res.status_code == 200
    assert trk_res.json()["expedited_requested"] is True

    # 4. Cancel standard order & initiate return workflow (eligible after cancel)
    cancel_res = await client.post(
        f"/api/orders/{std_num}/cancel",
        headers=hdr,
        json={"reason": "Customer changed mind"},
    )
    assert cancel_res.status_code == 200

    ret_res = await client.post(
        "/api/returns",
        headers=hdr,
        json={"order_number": std_num, "reason": "Cancelled order auto-refund"},
    )
    assert ret_res.status_code == 201, ret_res.text
    assert ret_res.json()["status"] == "approved"

    list_ret = await client.get("/api/returns", headers=hdr)
    assert list_ret.status_code == 200
    assert len(list_ret.json()) == 1

    # 5. CRM detail shows orders and refunds
    crm = await client.get(f"/api/customers/{cust_id}", headers=hdr)
    assert crm.status_code == 200
    assert len(crm.json()["orders"]) == 2
    assert len(crm.json()["refunds"]) == 1


@pytest.mark.asyncio
async def test_phase2_cross_tenant_isolation(client):
    """Tenant B must never view or modify Tenant A customers, orders, shipments, or products."""
    hdr_a = await _signup_headers(client, "tenant-alpha-p2", "alpha_owner")
    hdr_b = await _signup_headers(client, "tenant-beta-p2", "beta_owner")

    c_a = (
        await client.post(
            "/api/customers",
            headers=hdr_a,
            json={"name": "Secret Buyer", "phone": "+919111222333"},
        )
    ).json()
    p_a = (
        await client.post(
            "/api/products",
            headers=hdr_a,
            json={"sku": "SECRET-SKU", "name": "Secret Item", "category": "Tech", "price": 999.0},
        )
    ).json()
    o_a = (
        await client.post(
            "/api/orders",
            headers=hdr_a,
            json={
                "customer_id": c_a["id"],
                "product_id": p_a["id"],
                "quantity": 1,
                "shipping_address": "Private St",
                "expedited_available": True,
            },
        )
    ).json()

    # Tenant B cannot read or act on Tenant A IDs/order numbers
    assert (await client.get(f"/api/customers/{c_a['id']}", headers=hdr_b)).status_code == 404
    assert (await client.get(f"/api/products/{p_a['id']}", headers=hdr_b)).status_code == 404
    assert (await client.get(f"/api/orders/{o_a['order_number']}", headers=hdr_b)).status_code == 404
    assert (await client.get(f"/api/shipments/{o_a['order_number']}", headers=hdr_b)).status_code == 404
    assert (await client.post(f"/api/shipments/{o_a['order_number']}/expedite", headers=hdr_b)).status_code == 400
    assert (await client.get("/api/customers", headers=hdr_b)).json() == []
    assert (await client.get("/api/shipments", headers=hdr_b)).json() == []

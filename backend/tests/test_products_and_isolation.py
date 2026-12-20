from datetime import date, timedelta
from tests.helpers import register_and_login


def test_product_crud_and_user_isolation(client):
    alice_headers, _ = register_and_login(client, "alice@example.com", full_name="Alice")
    bob_headers, _ = register_and_login(client, "bob@example.com", full_name="Bob")

    # Alice creates product
    p_payload = {
        "name": "MacBook Pro 14",
        "brand": "Apple",
        "model_number": "MRX33LL/A",
        "serial_number": "C02XYZ1234",
        "category": "Computing",
        "purchase_date": (date.today() - timedelta(days=120)).isoformat(),
        "purchase_price": 1999.0,
        "currency": "USD",
        "seller_name": "Apple Store",
        "invoice_number": "INV-1001",
        "condition_status": "Excellent",
        "warranty": {
            "warranty_type": "Manufacturer",
            "duration_months": 12,
        },
    }
    create_resp = client.post("/api/v1/products", json=p_payload, headers=alice_headers)
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    product_id = created["id"]
    assert created["product_uid"].startswith("PRX-")
    assert created["warranty"]["status"] == "Active"
    assert created["health_score"] == 100

    # Bob cannot see Alice's product in list or access detail/update/delete
    bob_list = client.get("/api/v1/products", headers=bob_headers)
    assert bob_list.status_code == 200
    assert len(bob_list.json()) == 0

    assert client.get(f"/api/v1/products/{product_id}", headers=bob_headers).status_code == 403
    assert client.patch(f"/api/v1/products/{product_id}", json={"name": "Hacked"}, headers=bob_headers).status_code == 403
    assert client.delete(f"/api/v1/products/{product_id}", headers=bob_headers).status_code == 403

    # Alice updates product
    upd = client.patch(
        f"/api/v1/products/{product_id}",
        json={"condition_status": "Fair"},
        headers=alice_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["health_score"] < 100

    # Alice deletes product
    delete_resp = client.delete(f"/api/v1/products/{product_id}", headers=alice_headers)
    assert delete_resp.status_code == 200
    assert client.get(f"/api/v1/products/{product_id}", headers=alice_headers).status_code == 404


def test_duplicate_prevention_and_product_uid_consistency(client):
    headers, _ = register_and_login(client, "unique@example.com", full_name="Unique User")

    payload = {
        "name": "Double Door Refrigerator",
        "brand": "Samsung",
        "model_number": "RT28C3032S8",
        "serial_number": "SAMPLE-SN-014",
        "category": "Appliances",
        "invoice_number": "SAMPLE-INV-2026-014",
    }
    first = client.post("/api/v1/products", json=payload, headers=headers)
    assert first.status_code == 201, first.text
    first_data = first.json()
    uid = first_data["product_uid"]
    pid = first_data["id"]

    # Re-submitting same serial/invoice must return 409 Conflict with existing product_uid
    dup = client.post("/api/v1/products", json=payload, headers=headers)
    assert dup.status_code == 409
    assert uid in dup.json()["detail"]

    # Verify identical product_uid across list, detail, passport, and dashboard
    listed = client.get("/api/v1/products", headers=headers).json()
    assert len(listed) == 1
    assert listed[0]["product_uid"] == uid

    detail = client.get(f"/api/v1/products/{pid}", headers=headers).json()
    assert detail["product_uid"] == uid

    passport = client.get(f"/api/v1/passport/product/{pid}", headers=headers).json()
    assert passport["product"]["product_uid"] == uid

    dash = client.get("/api/v1/reports/dashboard", headers=headers).json()
    assert dash["recent_activities"][0]["product_id"] == pid

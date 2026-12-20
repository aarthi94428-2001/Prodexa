from datetime import date, timedelta
from tests.helpers import register_and_login
from app.db.seed import seed_demo_data


def test_maintenance_repairs_alerts_and_reports_flow(client):
    headers, _ = register_and_login(client, "lifecycle@example.com")

    prod = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Precision Espresso Maker",
            "brand": "Breville",
            "purchase_date": (date.today() - timedelta(days=345)).isoformat(),
            "purchase_price": 750.0,
            "condition_status": "Good",
            "warranty": {"warranty_type": "Manufacturer", "duration_months": 12},
        },
    ).json()
    pid = prod["id"]

    # Log maintenance (+3 bonus capped cleanly)
    m_resp = client.post(
        f"/api/v1/maintenance/product/{pid}",
        headers=headers,
        json={
            "title": "Descaling & water filter replacement",
            "maintenance_type": "Routine",
            "performed_at": date.today().isoformat(),
            "cost": 25.0,
        },
    )
    assert m_resp.status_code == 201

    # Log repair (reduces health score)
    r_resp = client.post(
        f"/api/v1/repairs/product/{pid}",
        headers=headers,
        json={
            "issue_description": "Pump pressure fluctuation",
            "repair_date": date.today().isoformat(),
            "cost": 120.0,
            "severity": "Moderate",
            "outcome": "Resolved",
        },
    )
    assert r_resp.status_code == 201

    # Alerts auto-sync should detect expiring soon warranty (~20 days left)
    alerts_resp = client.get("/api/v1/alerts", headers=headers)
    assert alerts_resp.status_code == 200
    assert len(alerts_resp.json()) >= 1

    # Dashboard analytics & health insights reflect real DB values
    dash = client.get("/api/v1/reports/dashboard", headers=headers)
    assert dash.status_code == 200
    d = dash.json()
    assert d["total_products"] == 1
    assert d["total_repairs"] == 1
    assert d["total_maintenance"] == 1
    assert d["total_repair_spend"] == 120.0

    # CSV export works
    csv_resp = client.get("/api/v1/reports/export/csv", headers=headers)
    assert csv_resp.status_code == 200
    assert "Precision Espresso Maker" in csv_resp.text


def test_demo_seed_idempotent_and_login(client, db_session):
    seed_demo_data(db_session)
    seed_demo_data(db_session)  # Idempotent second call

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "demo@prodexa.ai", "password": "DemoUser@123"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    prods = client.get(
        "/api/v1/products",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert prods.status_code == 200
    assert len(prods.json()) == 3


def test_warranty_expiry_boundaries_and_skip_rules(client):
    headers, _ = register_and_login(client, "alertbounds@example.com")
    today = date.today()

    def _create_prod(name, end_offset=None, with_warranty=True, archived=False):
        payload = {"name": name, "brand": "TestBrand"}
        if with_warranty:
            payload["warranty"] = {
                "warranty_type": "Manufacturer",
                "end_date": (today + timedelta(days=end_offset)).isoformat()
                if end_offset is not None
                else None,
            }
        resp = client.post("/api/v1/products", headers=headers, json=payload)
        assert resp.status_code == 201, resp.text
        prod = resp.json()
        if archived:
            patch_arch = client.patch(
                f"/api/v1/products/{prod['id']}",
                headers=headers,
                json={"is_archived": True},
            )
            assert patch_arch.status_code == 200
        return prod

    p_active = _create_prod("Active 31d", end_offset=31)
    p_30 = _create_prod("Expiring 30d", end_offset=30)
    p_8 = _create_prod("Expiring 8d", end_offset=8)
    p_7 = _create_prod("Expiring 7d", end_offset=7)
    p_0 = _create_prod("Expiring Today", end_offset=0)
    p_expired = _create_prod("Expired 5d", end_offset=-5)
    p_no_end = _create_prod("No End Date", end_offset=None, with_warranty=True)
    p_no_warranty = _create_prod("No Warranty", with_warranty=False)
    p_archived = _create_prod("Archived Expiring", end_offset=5, archived=True)

    alerts_resp = client.get("/api/v1/alerts", headers=headers)
    assert alerts_resp.status_code == 200
    by_pid = {a["product_id"]: a for a in alerts_resp.json()}

    assert p_active["id"] not in by_pid
    assert p_no_end["id"] not in by_pid
    assert p_no_warranty["id"] not in by_pid
    assert p_archived["id"] not in by_pid

    assert by_pid[p_30["id"]]["severity"] == "warning"
    assert "Expiring Soon" in by_pid[p_30["id"]]["title"]
    assert by_pid[p_8["id"]]["severity"] == "warning"
    assert by_pid[p_7["id"]]["severity"] == "urgent"
    assert by_pid[p_0["id"]]["severity"] == "urgent"
    assert "0 day(s) remaining" in by_pid[p_0["id"]]["message"]
    assert by_pid[p_expired["id"]]["severity"] == "urgent"
    assert "Warranty Expired" in by_pid[p_expired["id"]]["title"]


def test_warranty_alert_sync_idempotency_dismissal_extension_and_escalation(client):
    headers, _ = register_and_login(client, "alertlifecycle@example.com")
    today = date.today()

    # Create product expiring in 20 days (warning) and another expiring in 45 days (outside 30d default)
    prod_20 = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Monitor 20d",
            "brand": "Dell",
            "warranty": {
                "warranty_type": "Manufacturer",
                "end_date": (today + timedelta(days=20)).isoformat(),
            },
        },
    ).json()
    prod_45 = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Laptop 45d",
            "brand": "Lenovo",
            "warranty": {
                "warranty_type": "Manufacturer",
                "end_date": (today + timedelta(days=45)).isoformat(),
            },
        },
    ).json()

    # Repeated GET /alerts and POST /sync must remain idempotent (no duplicate alerts)
    first_list = client.get("/api/v1/alerts", headers=headers).json()
    assert len(first_list) == 1
    alert_20 = first_list[0]
    assert alert_20["product_id"] == prod_20["id"]
    assert alert_20["severity"] == "warning"

    sync_repeat = client.post("/api/v1/alerts/sync?remind_days_before=30", headers=headers)
    assert sync_repeat.status_code == 200
    assert sync_repeat.json()["new_alerts"] == 0
    assert len(client.get("/api/v1/alerts", headers=headers).json()) == 1

    # Custom reminder window validation (1..365)
    for bad_days in (0, -5, 366):
        bad_sync = client.post(f"/api/v1/alerts/sync?remind_days_before={bad_days}", headers=headers)
        assert bad_sync.status_code == 422

    # Custom 60-day window catches prod_45 and persists across subsequent GET /alerts
    sync_60 = client.post("/api/v1/alerts/sync?remind_days_before=60", headers=headers)
    assert sync_60.status_code == 200
    assert sync_60.json()["new_alerts"] == 1
    assert sync_60.json()["remind_days_before"] == 60

    after_60_get = client.get("/api/v1/alerts", headers=headers).json()
    assert {a["product_id"] for a in after_60_get} == {prod_20["id"], prod_45["id"]}
    assert all(a["remind_days_before"] == 60 for a in after_60_get)

    # Mark prod_20 warning alert as read; unchanged sync preserves is_read=True
    mark_read = client.patch(
        f"/api/v1/alerts/{alert_20['id']}",
        headers=headers,
        json={"is_read": True},
    )
    assert mark_read.status_code == 200
    assert mark_read.json()["is_read"] is True

    still_read = client.get("/api/v1/alerts", headers=headers).json()
    read_20 = next(a for a in still_read if a["product_id"] == prod_20["id"])
    assert read_20["is_read"] is True

    # Escalate prod_20 from warning (20d) to urgent (5d): must reset is_read to False
    client.patch(
        f"/api/v1/products/{prod_20['id']}",
        headers=headers,
        json={
            "warranty": {
                "warranty_type": "Manufacturer",
                "end_date": (today + timedelta(days=5)).isoformat(),
            }
        },
    )
    escalated = next(
        a for a in client.get("/api/v1/alerts", headers=headers).json() if a["product_id"] == prod_20["id"]
    )
    assert escalated["severity"] == "urgent"
    assert escalated["is_read"] is False

    # Dismiss escalated prod_20 alert -> subsequent GET/sync must NOT immediately regenerate it
    dismiss_resp = client.patch(
        f"/api/v1/alerts/{escalated['id']}",
        headers=headers,
        json={"is_dismissed": True},
    )
    assert dismiss_resp.status_code == 200
    assert dismiss_resp.json()["is_dismissed"] is True

    after_dismiss = client.get("/api/v1/alerts", headers=headers).json()
    assert all(a["product_id"] != prod_20["id"] for a in after_dismiss)
    assert client.post("/api/v1/alerts/sync?remind_days_before=60", headers=headers).json()["new_alerts"] == 0
    assert all(a["product_id"] != prod_20["id"] for a in client.get("/api/v1/alerts", headers=headers).json())

    # Materially changing warranty end_date on dismissed alert (to expired) reactivates notification
    client.patch(
        f"/api/v1/products/{prod_20['id']}",
        headers=headers,
        json={
            "warranty": {
                "warranty_type": "Manufacturer",
                "end_date": (today - timedelta(days=2)).isoformat(),
            }
        },
    )
    after_material_change = client.get("/api/v1/alerts", headers=headers).json()
    reactivated = next((a for a in after_material_change if a["product_id"] == prod_20["id"]), None)
    assert reactivated is not None
    assert "Warranty Expired" in reactivated["title"]

    # Extending prod_45 warranty beyond 60-day window resolves stale active alert without deleting history
    client.patch(
        f"/api/v1/products/{prod_45['id']}",
        headers=headers,
        json={
            "warranty": {
                "warranty_type": "Extended",
                "end_date": (today + timedelta(days=240)).isoformat(),
            }
        },
    )
    active_after_ext = client.get("/api/v1/alerts", headers=headers).json()
    assert all(a["product_id"] != prod_45["id"] for a in active_after_ext)

    all_with_history = client.get("/api/v1/alerts?include_dismissed=true", headers=headers).json()
    historical_45 = [a for a in all_with_history if a["product_id"] == prod_45["id"]]
    assert len(historical_45) >= 1
    assert all(a["is_dismissed"] is True for a in historical_45)


def test_custom_alerts_and_ownership_isolation(client):
    owner_headers, _ = register_and_login(client, "alertowner@example.com")
    other_headers, _ = register_and_login(client, "alertother@example.com")

    owner_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Dishwasher",
            "brand": "Bosch",
            "warranty": {
                "warranty_type": "Manufacturer",
                "end_date": (date.today() + timedelta(days=10)).isoformat(),
            },
        },
    ).json()

    # Unauthenticated access rejected
    assert client.get("/api/v1/alerts").status_code in (401, 403)
    assert client.post("/api/v1/alerts/sync").status_code in (401, 403)

    # Custom reminder creation works for owner
    custom = client.post(
        "/api/v1/alerts",
        headers=owner_headers,
        json={
            "product_id": owner_prod["id"],
            "alert_type": "maintenance_due",
            "severity": "info",
            "title": "Clean dishwasher filter",
            "message": "Monthly filter rinse reminder",
            "remind_days_before": 14,
        },
    )
    assert custom.status_code == 201
    custom_id = custom.json()["id"]

    # Invalid or unowned product_id returns 404
    assert (
        client.post(
            "/api/v1/alerts",
            headers=other_headers,
            json={
                "product_id": owner_prod["id"],
                "title": "Unauthorized product alert",
                "message": "Should fail ownership lookup",
            },
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/alerts",
            headers=owner_headers,
            json={
                "product_id": 999999,
                "title": "Missing product alert",
                "message": "Should return 404",
            },
        ).status_code
        == 404
    )

    # Ownership isolation on GET and PATCH
    assert client.get("/api/v1/alerts", headers=other_headers).json() == []
    assert (
        client.patch(
            f"/api/v1/alerts/{custom_id}",
            headers=other_headers,
            json={"is_read": True},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            "/api/v1/alerts/999999",
            headers=owner_headers,
            json={"is_read": True},
        ).status_code
        == 404
    )


def test_reminder_window_preferences_persistence_30_60_90_zero_and_dismissed(client):
    user1_headers, _ = register_and_login(client, "winuser1@example.com")
    user2_headers, _ = register_and_login(client, "winuser2@example.com")
    today = date.today()

    # Unauthenticated request rejected
    assert client.get("/api/v1/alerts/preferences").status_code in (401, 403)

    # Fresh unconfigured user defaults to 30 with is_default=True
    init_pref = client.get("/api/v1/alerts/preferences", headers=user1_headers)
    assert init_pref.status_code == 200
    assert init_pref.json() == {"remind_days_before": 30, "is_default": True}

    # Add product expiring in 75 days (outside both 30 and 60, inside 90)
    prod = client.post(
        "/api/v1/products",
        headers=user1_headers,
        json={
            "name": "OLED Display",
            "brand": "LG",
            "warranty": {
                "warranty_type": "Manufacturer",
                "end_date": (today + timedelta(days=75)).isoformat(),
            },
        },
    ).json()

    # Select 60 days and sync with ZERO active alerts
    sync_60 = client.post("/api/v1/alerts/sync?remind_days_before=60", headers=user1_headers)
    assert sync_60.status_code == 200
    assert sync_60.json()["new_alerts"] == 0
    assert sync_60.json()["remind_days_before"] == 60

    # Simulate refresh: GET /alerts (0 alerts) + GET /alerts/preferences -> still 60!
    assert client.get("/api/v1/alerts", headers=user1_headers).json() == []
    pref_60 = client.get("/api/v1/alerts/preferences", headers=user1_headers)
    assert pref_60.status_code == 200
    assert pref_60.json() == {"remind_days_before": 60, "is_default": False}

    # Select 90 days and sync -> generates alert for 75-day product
    sync_90 = client.post("/api/v1/alerts/sync?remind_days_before=90", headers=user1_headers)
    assert sync_90.status_code == 200
    assert sync_90.json()["new_alerts"] == 1
    assert sync_90.json()["remind_days_before"] == 90

    alerts_90 = client.get("/api/v1/alerts", headers=user1_headers).json()
    assert len(alerts_90) == 1
    assert alerts_90[0]["product_id"] == prod["id"]
    assert client.get("/api/v1/alerts/preferences", headers=user1_headers).json() == {
        "remind_days_before": 90,
        "is_default": False,
    }

    # Dismiss the alert -> 0 active alerts on refresh, yet window remains 90
    dismiss = client.patch(
        f"/api/v1/alerts/{alerts_90[0]['id']}",
        headers=user1_headers,
        json={"is_dismissed": True},
    )
    assert dismiss.status_code == 200
    assert client.get("/api/v1/alerts", headers=user1_headers).json() == []
    assert client.get("/api/v1/alerts/preferences", headers=user1_headers).json() == {
        "remind_days_before": 90,
        "is_default": False,
    }

    # Explicitly changing back to 30 days persists 30 (is_default=False) even with 0 active alerts
    sync_30 = client.post("/api/v1/alerts/sync?remind_days_before=30", headers=user1_headers)
    assert sync_30.status_code == 200
    assert sync_30.json()["remind_days_before"] == 30
    assert client.get("/api/v1/alerts/preferences", headers=user1_headers).json() == {
        "remind_days_before": 30,
        "is_default": False,
    }

    # User 2 remains isolated at default 30
    assert client.get("/api/v1/alerts/preferences", headers=user2_headers).json() == {
        "remind_days_before": 30,
        "is_default": True,
    }

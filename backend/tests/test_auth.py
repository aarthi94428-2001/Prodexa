from datetime import datetime, timedelta, timezone
import jwt
from app.core.security import decode_access_token, settings
from tests.helpers import register_and_login, create_admin_headers


def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"


def test_register_login_and_me(client):
    headers, user = register_and_login(client, "alice@example.com", "AlicePass@123", "Alice")
    assert user["email"] == "alice@example.com"
    assert user["role"] == "user"

    # Duplicate registration should fail with 409
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "AlicePass@123", "full_name": "Alice"},
    )
    assert dup.status_code == 409

    # Wrong password rejected
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    # Valid /me check
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"


def test_unauthenticated_access_rejected(client):
    resp = client.get("/api/v1/products")
    assert resp.status_code == 401


def test_jwt_token_purpose_separation_and_rbac(client, db_session):
    user_headers, user = register_and_login(client, "purposeuser@example.com", "StrongPass@123", "Purpose User")
    admin_headers, admin_user = create_admin_headers(client, db_session, email="purposeadmin@example.com")

    # 1. Valid access token carries purpose='access' and is accepted
    access_token = user_headers["Authorization"].split(" ", 1)[1]
    assert decode_access_token(access_token)["purpose"] == "access"
    assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 200

    # Create a product and obtain a genuine claim_analysis token
    prod = client.post(
        "/api/v1/products",
        headers=user_headers,
        json={"name": "Laptop", "brand": "Dell", "serial_number": "DL-PURPOSE-01"},
    ).json()
    analyze_resp = client.post(
        "/api/v1/claims/analyze",
        headers=user_headers,
        json={
            "product_id": prod["id"],
            "issue_summary": "Hinge stiffness issue",
            "issue_description": "Left display hinge makes clicking sound when opened or closed.",
        },
    )
    assert analyze_resp.status_code == 200
    claim_analysis_token = analyze_resp.json()["analysis_token"]

    # 2. Claim analysis token used as Bearer token must be rejected with 401
    for path in ("/api/v1/auth/me", "/api/v1/products"):
        bad_resp = client.get(path, headers={"Authorization": f"Bearer {claim_analysis_token}"})
        assert bad_resp.status_code == 401

    # 3. Missing-purpose (legacy) token must be rejected with 401
    now = datetime.now(timezone.utc)
    legacy_token = jwt.encode(
        {
            "sub": str(user["id"]),
            "role": user["role"],
            "iat": now,
            "exp": now + timedelta(minutes=30),
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {legacy_token}"}).status_code == 401

    # Also verify legacy token cannot impersonate admin
    legacy_admin_token = jwt.encode(
        {
            "sub": str(admin_user["id"]),
            "role": "admin",
            "iat": now,
            "exp": now + timedelta(minutes=30),
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    assert (
        client.get("/api/v1/admin/stats", headers={"Authorization": f"Bearer {legacy_admin_token}"}).status_code
        == 401
    )

    # 4. Unknown-purpose token must be rejected with 401
    for bad_purpose in ("password_reset", "refresh", "admin_invite", ""):
        other_purpose_token = jwt.encode(
            {
                "purpose": bad_purpose,
                "sub": str(user["id"]),
                "role": user["role"],
                "iat": now,
                "exp": now + timedelta(minutes=30),
            },
            settings.SECRET_KEY,
            algorithm=settings.ALGORITHM,
        )
        assert (
            client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {other_purpose_token}"}).status_code
            == 401
        )

    # 5. Malformed token must be rejected with 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401

    # 6. Normal claim analysis token verification still works when paired with valid Bearer access token
    create_claim = client.post(
        "/api/v1/claims",
        headers=user_headers,
        json={
            "product_id": prod["id"],
            "issue_summary": "Hinge stiffness issue",
            "issue_description": "Left display hinge makes clicking sound when opened or closed.",
            "analysis_token": claim_analysis_token,
            "status": "Draft",
        },
    )
    assert create_claim.status_code == 201

    # 7. Admin vs normal-user authorization remains unchanged
    assert client.get("/api/v1/admin/stats", headers=user_headers).status_code == 403
    assert client.get("/api/v1/admin/stats", headers=admin_headers).status_code == 200

from fastapi.testclient import TestClient
from app.core.security import hash_password
from app.models.user import User


def register_and_login(
    client: TestClient,
    email: str,
    password: str = "StrongPass@123",
    full_name: str = "Test User",
):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]


def create_admin_headers(client: TestClient, db_session, email: str = "admin@example.com"):
    admin = User(
        email=email,
        full_name="System Admin",
        hashed_password=hash_password("AdminPass@123"),
        role="admin",
        is_active=True,
    )
    db_session.add(admin)
    db_session.commit()
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "AdminPass@123"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, resp.json()["user"]

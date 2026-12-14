"""Role-based access control: viewer / admin / superadmin."""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.helpers import API, csrf_headers, login, make_admin

PASSWORD = "correct horse battery"


def _login_as(client: TestClient, db: Session, role: str, email: str) -> None:
    make_admin(db, email=email, password=PASSWORD, role=role)
    login(client, email, PASSWORD)


def test_viewer_can_read(client: TestClient, db: Session) -> None:
    _login_as(client, db, "viewer", "viewer@example.com")
    assert client.get(f"{API}/domains").status_code == 200
    assert client.get(f"{API}/mailboxes").status_code == 200
    assert client.get(f"{API}/stats/overview").status_code == 200


def test_viewer_cannot_write(client: TestClient, db: Session) -> None:
    _login_as(client, db, "viewer", "viewer@example.com")
    assert client.post(f"{API}/tls/reconcile", headers=csrf_headers(client)).status_code == 403
    response = client.post(
        f"{API}/domains",
        json={"name": "viewer.example"},
        headers=csrf_headers(client),
    )
    assert response.status_code == 403
    assert response.json() == {"detail": "Insufficient permissions"}


def test_admin_can_manage_domains(client: TestClient, db: Session) -> None:
    _login_as(client, db, "admin", "manager@example.com")
    created = client.post(
        f"{API}/domains",
        json={"name": "managed.example", "description": "test"},
        headers=csrf_headers(client),
    )
    assert created.status_code == 200
    domain_id = created.json()["id"]

    patched = client.patch(
        f"{API}/domains/{domain_id}",
        json={"description": "updated"},
        headers=csrf_headers(client),
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "updated"


def test_admin_cannot_manage_admins(client: TestClient, db: Session) -> None:
    _login_as(client, db, "admin", "manager@example.com")
    assert client.get(f"{API}/admins").status_code == 403
    response = client.post(
        f"{API}/admins",
        json={"email": "new@example.com", "password": "password123", "role": "admin"},
        headers=csrf_headers(client),
    )
    assert response.status_code == 403


def test_superadmin_can_manage_admins(client: TestClient, db: Session) -> None:
    _login_as(client, db, "superadmin", "root@example.com")
    listing = client.get(f"{API}/admins")
    assert listing.status_code == 200
    assert any(item["email"] == "root@example.com" for item in listing.json())

    created = client.post(
        f"{API}/admins",
        json={"email": "second@example.com", "password": "password123", "role": "admin"},
        headers=csrf_headers(client),
    )
    assert created.status_code == 200
    assert created.json()["role"] == "admin"

    admin_id = created.json()["id"]
    deleted = client.delete(f"{API}/admins/{admin_id}", headers=csrf_headers(client))
    assert deleted.status_code == 200


def test_superadmin_cannot_delete_self(client: TestClient, db: Session) -> None:
    _login_as(client, db, "superadmin", "root@example.com")
    me = client.get(f"{API}/auth/me").json()
    response = client.delete(f"{API}/admins/{me['id']}", headers=csrf_headers(client))
    assert response.status_code == 400


def test_unknown_api_path_is_json_404(client: TestClient, db: Session) -> None:
    _login_as(client, db, "admin", "manager@example.com")
    response = client.get(f"{API}/definitely-not-an-endpoint")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found"}


def test_security_headers_are_set(client: TestClient, db: Session) -> None:
    _login_as(client, db, "admin", "manager@example.com")
    response = client.get(f"{API}/auth/me")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["Cache-Control"] == "no-store"


def test_non_api_paths_do_not_require_auth(client: TestClient, db: Session) -> None:
    _ = db
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    root = client.get("/", follow_redirects=False)
    assert root.status_code == 307
    assert root.headers["location"] == "/admin/"

    # SPA paths are not blocked by the API security layer.
    spa = client.get("/admin/some/spa/route")
    assert spa.status_code in (200, 404)

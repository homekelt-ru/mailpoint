"""CSRF double-submit protection for non-GET API calls."""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.helpers import API, csrf_headers, login, make_admin

PASSWORD = "correct horse battery"
EMAIL = "csrf@example.com"


def test_get_does_not_require_csrf(client: TestClient, db: Session) -> None:
    make_admin(db, email=EMAIL, password=PASSWORD)
    login(client, EMAIL, PASSWORD)
    response = client.get(f"{API}/domains")
    assert response.status_code == 200


def test_post_without_csrf_header_is_rejected(client: TestClient, db: Session) -> None:
    make_admin(db, email=EMAIL, password=PASSWORD)
    login(client, EMAIL, PASSWORD)
    response = client.post(f"{API}/domains", json={"name": "noccsrf.example"})
    assert response.status_code == 403
    assert response.json() == {"detail": "CSRF token mismatch"}


def test_post_with_wrong_csrf_token_is_rejected(client: TestClient, db: Session) -> None:
    make_admin(db, email=EMAIL, password=PASSWORD)
    login(client, EMAIL, PASSWORD)
    response = client.post(
        f"{API}/domains",
        json={"name": "badcsrf.example"},
        headers={"X-CSRF-Token": "not-the-right-token"},
    )
    assert response.status_code == 403


def test_post_with_valid_csrf_token_succeeds(client: TestClient, db: Session) -> None:
    make_admin(db, email=EMAIL, password=PASSWORD)
    login(client, EMAIL, PASSWORD)
    response = client.post(
        f"{API}/domains",
        json={"name": "okcsrf.example"},
        headers=csrf_headers(client),
    )
    assert response.status_code == 200
    assert response.json()["name"] == "okcsrf.example"


def test_cookie_and_header_must_both_match_session(client: TestClient, db: Session) -> None:
    make_admin(db, email=EMAIL, password=PASSWORD)
    login(client, EMAIL, PASSWORD)
    stale_cookie_token = client.cookies.get("mp_csrf")
    assert stale_cookie_token
    # Attacker-controlled cookie + matching header still fail: the token must be
    # the one derived from the session id.
    client.cookies.set("mp_csrf", "attacker-token")
    response = client.post(
        f"{API}/domains",
        json={"name": "evil.example"},
        headers={"X-CSRF-Token": "attacker-token"},
    )
    assert response.status_code == 403
    client.cookies.set("mp_csrf", stale_cookie_token)


def test_login_is_csrf_exempt(client: TestClient, db: Session) -> None:
    make_admin(db, email=EMAIL, password=PASSWORD)
    response = client.post(
        f"{API}/auth/login",
        json={"email": EMAIL, "password": PASSWORD},
    )
    assert response.status_code == 200


def test_unauthenticated_write_is_401(client: TestClient, db: Session) -> None:
    _ = db
    response = client.post(f"{API}/domains", json={"name": "anonymous.example"})
    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}

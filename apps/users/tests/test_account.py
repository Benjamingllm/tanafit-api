import pytest
from rest_framework_simplejwt.tokens import AccessToken

from apps.users.models import User

EMAIL = "alice@example.com"
PASSWORD = "motdepasse-test-1"


@pytest.fixture
def alice(db):
    return User.objects.create_user(email=EMAIL, password=PASSWORD)


def auth(user):
    return {"Authorization": f"Bearer {AccessToken.for_user(user)}"}


@pytest.mark.django_db
def test_register_creates_account(client):
    response = client.post(
        "/api/auth/register/",
        data={"email": "Alice@Example.com", "password": PASSWORD},
        content_type="application/json",
    )

    assert response.status_code == 201
    assert response.json()["email"] == EMAIL
    assert "password" not in response.json()


@pytest.mark.django_db
def test_register_refuses_existing_email(client):
    User.objects.create_user(email=EMAIL, password=PASSWORD)

    response = client.post(
        "/api/auth/register/",
        data={"email": EMAIL.upper(), "password": PASSWORD},
        content_type="application/json",
    )

    assert response.status_code == 400
    assert "email" in response.json()


@pytest.mark.django_db
def test_register_refuses_weak_password(client):
    response = client.post(
        "/api/auth/register/",
        data={"email": EMAIL, "password": "123"},
        content_type="application/json",
    )

    assert response.status_code == 400
    assert "password" in response.json()


@pytest.mark.django_db
def test_me_requires_token(client):
    response = client.get("/api/auth/me/")

    assert response.status_code == 401


@pytest.mark.django_db
def test_me_returns_connected_user(client):
    User.objects.create_user(email=EMAIL, password=PASSWORD)
    login = client.post(
        "/api/auth/login/",
        data={"email": EMAIL, "password": PASSWORD},
        content_type="application/json",
    )
    token = login.json()["access"]

    response = client.get("/api/auth/me/", headers={"Authorization": "Bearer " + token})

    assert response.status_code == 200
    assert response.json()["email"] == EMAIL


def test_me_returns_load_index(client, alice):
    response = client.get("/api/auth/me/", headers=auth(alice))

    assert response.status_code == 200
    assert response.json()["indice_charge"] == "RIR"


def test_me_patch_changes_load_index(client, alice):
    response = client.patch(
        "/api/auth/me/",
        data={"indice_charge": "RPE"},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 200
    alice.refresh_from_db()
    assert alice.indice_charge == "RPE"


def test_me_patch_changes_names(client, alice):
    response = client.patch(
        "/api/auth/me/",
        data={"first_name": "Alice", "last_name": "Martin"},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 200
    alice.refresh_from_db()
    assert (alice.first_name, alice.last_name) == ("Alice", "Martin")


def test_me_patch_refuses_unknown_load_index(client, alice):
    response = client.patch(
        "/api/auth/me/",
        data={"indice_charge": "XYZ"},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 400
    alice.refresh_from_db()
    assert alice.indice_charge == "RIR"


def test_me_patch_keeps_email(client, alice):
    response = client.patch(
        "/api/auth/me/",
        data={"email": "pirate@example.com"},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 200
    alice.refresh_from_db()
    assert alice.email == EMAIL

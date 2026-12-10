import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from apps.users.models import User
from apps.workouts.models import Template, Workout

PASSWORD = "motdepasse-test-1"


@pytest.fixture
def alice(db):
    return User.objects.create_user(email="alice@example.com", password=PASSWORD)


@pytest.fixture
def bob(db):
    return User.objects.create_user(email="bob@example.com", password=PASSWORD)


def auth(user):
    return {"Authorization": f"Bearer {AccessToken.for_user(user)}"}


@pytest.mark.django_db
def test_templates_requires_token(client):
    response = client.get(reverse("template-list"))

    assert response.status_code == 401


def test_templates_returns_only_own_templates(client, alice, bob):
    Template.objects.create(name="Haut du corps", user=alice)
    Template.objects.create(name="Bas du corps", user=bob)

    response = client.get(reverse("template-list"), headers=auth(alice))

    assert response.status_code == 200
    assert [template["name"] for template in response.json()] == ["Haut du corps"]


def test_template_detail_hides_owner(client, alice):
    template = Template.objects.create(name="Haut du corps", user=alice)

    response = client.get(reverse("template-detail", args=[template.pk]), headers=auth(alice))

    assert response.status_code == 200
    assert response.json() == {"id": template.pk, "name": "Haut du corps"}


def test_create_template_belongs_to_connected_user(client, alice, bob):
    response = client.post(
        reverse("template-list"),
        data={"name": "Haut du corps", "user": bob.pk},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 201
    template = Template.objects.get(pk=response.json()["id"])
    assert template.user == alice


def test_update_changes_own_template(client, alice):
    template = Template.objects.create(name="Haut du corps", user=alice)

    response = client.patch(
        reverse("template-detail", args=[template.pk]),
        data={"name": "Haut lourd"},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 200
    template.refresh_from_db()
    assert template.name == "Haut lourd"


def test_delete_removes_own_template(client, alice):
    template = Template.objects.create(name="Haut du corps", user=alice)

    response = client.delete(reverse("template-detail", args=[template.pk]), headers=auth(alice))

    assert response.status_code == 204
    assert not Template.objects.filter(pk=template.pk).exists()


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
def test_other_user_template_is_not_found(client, alice, bob, method):
    template = Template.objects.create(name="Bas du corps", user=bob)
    send = getattr(client, method)

    response = send(
        reverse("template-detail", args=[template.pk]),
        data={"name": "Piraté"},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 404
    assert Template.objects.filter(pk=template.pk, name="Bas du corps").exists()


def test_delete_template_keeps_its_workouts(client, alice):
    template = Template.objects.create(name="Haut du corps", user=alice)
    workout = Workout.objects.create(
        date=timezone.now(), user=alice, template=template, name="Push"
    )

    response = client.delete(reverse("template-detail", args=[template.pk]), headers=auth(alice))

    assert response.status_code == 204
    workout.refresh_from_db()
    assert workout.template is None

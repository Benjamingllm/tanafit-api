from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from apps.users.models import User
from apps.workouts.models import Exercise, MuscleGroup, Template, Workout


@pytest.fixture
def alice(db):
    return User.objects.create_user(email="alice@example.com", password="motdepasse-test-1")


def auth(user):
    return {"Authorization": f"Bearer {AccessToken.for_user(user)}"}


def names(response):
    return [item["name"] for item in response.json()["results"]]


@pytest.mark.parametrize(
    "route", ["workout-list", "template-list", "musclegroup-list", "exercise-list"]
)
def test_lists_are_paginated(client, alice, route):
    response = client.get(reverse(route), headers=auth(alice))

    assert response.status_code == 200
    assert set(response.json()) == {"count", "next", "previous", "results"}


def test_list_pages_hold_20_items(client, alice):
    for number in range(21):
        Template.objects.create(name=f"Template {number:02}", user=alice)

    first_page = client.get(reverse("template-list"), headers=auth(alice))
    second_page = client.get(first_page.json()["next"], headers=auth(alice))

    assert first_page.json()["count"] == 21
    assert len(first_page.json()["results"]) == 20
    assert names(second_page) == ["Template 20"]


def test_page_size_can_be_chosen(client, alice):
    for number in range(7):
        Template.objects.create(name=f"Template {number}", user=alice)

    response = client.get(reverse("template-list"), {"page_size": 5}, headers=auth(alice))

    assert len(response.json()["results"]) == 5


def test_page_size_is_capped_at_100(client, alice):
    MuscleGroup.objects.bulk_create(MuscleGroup(name=f"Groupe {n:03}") for n in range(101))

    response = client.get(reverse("musclegroup-list"), {"page_size": 500}, headers=auth(alice))

    assert len(response.json()["results"]) == 100


def test_workouts_are_listed_most_recent_first(client, alice):
    now = timezone.now()
    Workout.objects.create(date=now - timedelta(days=2), user=alice, name="Ancienne")
    Workout.objects.create(date=now, user=alice, name="Récente")
    Workout.objects.create(date=now - timedelta(days=1), user=alice, name="Hier")

    response = client.get(reverse("workout-list"), headers=auth(alice))

    assert names(response) == ["Récente", "Hier", "Ancienne"]


def test_workouts_on_same_date_are_listed_last_created_first(client, alice):
    now = timezone.now()
    Workout.objects.create(date=now, user=alice, name="Matin")
    Workout.objects.create(date=now, user=alice, name="Soir")

    response = client.get(reverse("workout-list"), headers=auth(alice))

    assert names(response) == ["Soir", "Matin"]


def test_templates_are_listed_by_name(client, alice):
    Template.objects.create(name="Push", user=alice)
    Template.objects.create(name="Jambes", user=alice)

    response = client.get(reverse("template-list"), headers=auth(alice))

    assert names(response) == ["Jambes", "Push"]


def test_muscle_groups_are_listed_by_name(client, alice):
    MuscleGroup.objects.create(name="Pectoraux")
    MuscleGroup.objects.create(name="Dos")

    response = client.get(reverse("musclegroup-list"), headers=auth(alice))

    assert names(response) == ["Dos", "Pectoraux"]


def test_exercises_are_listed_by_name(client, alice):
    back = MuscleGroup.objects.create(name="Dos")
    Exercise.objects.create(name="Tractions", muscle_group=back)
    Exercise.objects.create(name="Rowing", muscle_group=back)

    response = client.get(reverse("exercise-list"), headers=auth(alice))

    assert names(response) == ["Rowing", "Tractions"]

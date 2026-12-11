import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from rest_framework_simplejwt.tokens import AccessToken

from apps.users.models import User
from apps.workouts.models import Exercise, MuscleGroup

PASSWORD = "motdepasse-test-1"


@pytest.fixture
def alice(db):
    return User.objects.create_user(email="alice@example.com", password=PASSWORD)


@pytest.fixture
def chest(db):
    return MuscleGroup.objects.create(name="Pectoraux")


@pytest.fixture
def back(db):
    return MuscleGroup.objects.create(name="Dos")


@pytest.fixture
def bench_press(chest):
    return Exercise.objects.create(name="Développé couché", muscle_group=chest)


@pytest.fixture
def pull_up(back):
    return Exercise.objects.create(name="Tractions", muscle_group=back)


def auth(user):
    return {"Authorization": f"Bearer {AccessToken.for_user(user)}"}


@pytest.mark.django_db
@pytest.mark.parametrize("route", ["musclegroup-list", "exercise-list"])
def test_catalogue_requires_token(client, route):
    response = client.get(reverse(route))

    assert response.status_code == 401


def test_muscle_groups_returns_all_groups(client, alice, chest, back):
    response = client.get(reverse("musclegroup-list"), headers=auth(alice))

    assert response.status_code == 200
    assert {group["name"] for group in response.json()["results"]} == {"Pectoraux", "Dos"}


def test_exercises_returns_all_exercises(client, alice, bench_press, pull_up):
    response = client.get(reverse("exercise-list"), headers=auth(alice))

    assert response.status_code == 200
    exercises = response.json()["results"]
    assert {exercise["name"] for exercise in exercises} == {"Développé couché", "Tractions"}


def test_exercise_detail_returns_its_muscle_group(client, alice, bench_press, chest):
    response = client.get(reverse("exercise-detail", args=[bench_press.pk]), headers=auth(alice))

    assert response.status_code == 200
    assert response.json() == {
        "id": bench_press.pk,
        "name": "Développé couché",
        "muscle_group": chest.pk,
    }


def test_muscle_group_detail_returns_the_group(client, alice, chest):
    response = client.get(reverse("musclegroup-detail", args=[chest.pk]), headers=auth(alice))

    assert response.status_code == 200
    assert response.json() == {"id": chest.pk, "name": "Pectoraux"}


@pytest.mark.parametrize("route", ["musclegroup-list", "exercise-list"])
def test_catalogue_refuses_creation(client, alice, route):
    response = client.post(
        reverse(route),
        data={"name": "Nouveau"},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 405


@pytest.mark.parametrize("method", ["patch", "delete"])
def test_catalogue_refuses_update_and_deletion(client, alice, bench_press, method):
    send = getattr(client, method)

    response = send(reverse("exercise-detail", args=[bench_press.pk]), headers=auth(alice))

    assert response.status_code == 405
    assert Exercise.objects.filter(pk=bench_press.pk, name="Développé couché").exists()


@pytest.mark.parametrize("length, valid", [(100, True), (101, False)])
def test_catalogue_names_are_limited_to_100_characters(chest, length, valid):
    exercise = Exercise(name="x" * length, muscle_group=chest)
    group = MuscleGroup(name="x" * length)

    for item in (group, exercise):
        if valid:
            item.full_clean()
        else:
            with pytest.raises(ValidationError) as error:
                item.full_clean()
            assert "name" in error.value.message_dict

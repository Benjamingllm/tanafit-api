from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from apps.users.models import User
from apps.workouts.models import Exercise, MuscleGroup, Set, Workout

PASSWORD = "motdepasse-test-1"


@pytest.fixture
def alice(db):
    return User.objects.create_user(email="alice@example.com", password=PASSWORD)


@pytest.fixture
def bob(db):
    return User.objects.create_user(email="bob@example.com", password=PASSWORD)


@pytest.fixture
def chest(db):
    return MuscleGroup.objects.create(name="Pectoraux")


@pytest.fixture
def bench_press(chest):
    return Exercise.objects.create(name="Développé couché", muscle_group=chest)


@pytest.fixture
def fly(chest):
    return Exercise.objects.create(name="Écarté", muscle_group=chest)


def auth(user):
    return {"Authorization": f"Bearer {AccessToken.for_user(user)}"}


def create_workout(user, name="Push", days_ago=0, activate=True):
    return Workout.objects.create(
        date=timezone.now() - timedelta(days=days_ago),
        user=user,
        activate=activate,
        name=name,
    )


def add_set(workout, exercise, position, reps=8, weight=80.0):
    return Set.objects.create(
        workout=workout,
        exercise=exercise,
        position=position,
        reps=reps,
        weight=weight,
        charge_index=2,
        is_warmup=False,
    )


def add_empty_set(workout, exercise, position):
    return Set.objects.create(
        workout=workout, exercise=exercise, position=position, is_warmup=False
    )


def get_history(client, user, exercise_pk):
    return client.get(reverse("exercise-history", args=[exercise_pk]), headers=auth(user))


@pytest.mark.django_db
def test_history_requires_token(client):
    response = client.get(reverse("exercise-history", args=[1]))

    assert response.status_code == 401


def test_history_of_unknown_exercise_returns_404(client, alice):
    response = get_history(client, alice, 999999)

    assert response.status_code == 404


def test_history_of_exercise_never_done_is_empty(client, alice, bench_press):
    response = get_history(client, alice, bench_press.pk)

    assert response.status_code == 200
    assert response.json()["results"] == []


def test_history_shows_workout_and_set_details(client, alice, bench_press):
    workout = create_workout(alice, name="Push")
    add_set(workout, bench_press, position=0, reps=6, weight=82.5)

    response = get_history(client, alice, bench_press.pk)

    assert response.status_code == 200
    [entry] = response.json()["results"]
    assert (entry["id"], entry["name"]) == (workout.pk, "Push")
    assert "date" in entry
    [set_data] = entry["sets"]
    assert (set_data["reps"], set_data["weight"], set_data["charge_index"]) == (6, 82.5, 2)
    assert set_data["is_warmup"] is False


def test_history_keeps_only_sets_of_the_exercise(client, alice, bench_press, fly):
    workout = create_workout(alice)
    bench_set = add_set(workout, bench_press, position=0)
    add_set(workout, fly, position=1)

    response = get_history(client, alice, bench_press.pk)

    [entry] = response.json()["results"]
    assert [set_data["id"] for set_data in entry["sets"]] == [bench_set.pk]


def test_history_skips_workouts_without_the_exercise(client, alice, bench_press, fly):
    add_set(create_workout(alice, name="Pecs"), bench_press, position=0)
    add_set(create_workout(alice, name="Écarté seul"), fly, position=0)

    response = get_history(client, alice, bench_press.pk)

    assert [entry["name"] for entry in response.json()["results"]] == ["Pecs"]


def test_history_lists_each_workout_once_with_sets_by_position(client, alice, bench_press):
    workout = create_workout(alice)
    second = add_set(workout, bench_press, position=1)
    first = add_set(workout, bench_press, position=0)

    response = get_history(client, alice, bench_press.pk)

    assert response.json()["count"] == 1
    [entry] = response.json()["results"]
    assert [set_data["id"] for set_data in entry["sets"]] == [first.pk, second.pk]


def test_history_lists_recent_workouts_first(client, alice, bench_press):
    add_set(create_workout(alice, name="Ancienne", days_ago=7), bench_press, position=0)
    add_set(create_workout(alice, name="Récente", days_ago=1), bench_press, position=0)

    response = get_history(client, alice, bench_press.pk)

    assert [entry["name"] for entry in response.json()["results"]] == ["Récente", "Ancienne"]


def test_history_ignores_other_user_workouts(client, alice, bob, bench_press):
    add_set(create_workout(bob), bench_press, position=0)

    response = get_history(client, alice, bench_press.pk)

    assert response.json()["results"] == []


def test_history_ignores_deleted_workouts(client, alice, bench_press):
    add_set(create_workout(alice, activate=False), bench_press, position=0)

    response = get_history(client, alice, bench_press.pk)

    assert response.json()["results"] == []


def test_history_ignores_empty_sets(client, alice, bench_press):
    workout = create_workout(alice)
    filled = add_set(workout, bench_press, position=0)
    add_empty_set(workout, bench_press, position=1)

    response = get_history(client, alice, bench_press.pk)

    [entry] = response.json()["results"]
    assert [set_data["id"] for set_data in entry["sets"]] == [filled.pk]


def test_history_skips_workout_with_only_empty_sets_of_the_exercise(
    client, alice, bench_press, fly
):
    workout = create_workout(alice)
    add_empty_set(workout, bench_press, position=0)
    add_set(workout, fly, position=1)

    response = get_history(client, alice, bench_press.pk)

    assert response.json()["results"] == []


def test_history_queries_do_not_grow_with_workouts(client, alice, bench_press):
    def count_history_queries():
        with CaptureQueriesContext(connection) as queries:
            response = get_history(client, alice, bench_press.pk)
        assert response.status_code == 200
        return len(queries)

    add_set(create_workout(alice), bench_press, position=0)
    with_one_workout = count_history_queries()
    for days_ago in [1, 2]:
        workout = create_workout(alice, days_ago=days_ago)
        add_set(workout, bench_press, position=0)
        add_set(workout, bench_press, position=1)

    assert count_history_queries() == with_one_workout

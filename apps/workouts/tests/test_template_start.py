from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from apps.users.models import User
from apps.workouts.models import Exercise, MuscleGroup, Set, Template, TemplateExercise, Workout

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


def add_line(template, exercise, set_amount, position):
    return TemplateExercise.objects.create(
        template=template,
        exercise=exercise,
        set_amount=set_amount,
        min_rep_amount=8,
        max_rep_amount=12,
        position=position,
    )


def create_template(user, name="Push", lines=()):
    template = Template.objects.create(name=name, user=user)
    for position, (exercise, set_amount) in enumerate(lines):
        add_line(template, exercise, set_amount, position)
    return template


def start(client, user, template_pk):
    return client.post(reverse("template-start", args=[template_pk]), headers=auth(user))


def create_workout(user, days_ago=1, activate=True):
    return Workout.objects.create(
        date=timezone.now() - timedelta(days=days_ago),
        user=user,
        activate=activate,
        name="Séance passée",
    )


def add_set(workout, exercise, position, reps, weight, charge_index=2, is_warmup=False):
    return Set.objects.create(
        workout=workout,
        exercise=exercise,
        position=position,
        reps=reps,
        weight=weight,
        charge_index=charge_index,
        is_warmup=is_warmup,
    )


def previous_values(set_data):
    return (
        set_data["previous_reps"],
        set_data["previous_weight"],
        set_data["previous_charge_index"],
    )


@pytest.mark.django_db
def test_start_requires_token(client):
    response = client.post(reverse("template-start", args=[1]))

    assert response.status_code == 401


def test_start_creates_workout_from_template(client, alice, bench_press):
    template = create_template(alice, name="Push", lines=[(bench_press, 3)])
    before = timezone.now()

    response = start(client, alice, template.pk)

    assert response.status_code == 201
    workout = Workout.objects.get(pk=response.json()["id"])
    assert (workout.user, workout.template, workout.name) == (alice, template, "Push")
    assert workout.activate is True
    assert before <= workout.date <= timezone.now()


def test_start_creates_empty_sets(client, alice, bench_press):
    template = create_template(alice, lines=[(bench_press, 3)])

    response = start(client, alice, template.pk)

    sets = response.json()["sets"]
    assert len(sets) == 3
    for set_data in sets:
        assert set_data["exercise"] == bench_press.pk
        assert (set_data["reps"], set_data["weight"], set_data["charge_index"]) == (
            None,
            None,
            None,
        )
        assert set_data["is_warmup"] is False
        assert previous_values(set_data) == (None, None, None)


def test_start_follows_template_order_across_exercises(client, alice, bench_press, fly):
    template = create_template(alice)
    add_line(template, bench_press, set_amount=3, position=1)
    add_line(template, fly, set_amount=2, position=0)

    response = start(client, alice, template.pk)

    sets = response.json()["sets"]
    assert [set_data["exercise"] for set_data in sets] == [fly.pk] * 2 + [bench_press.pk] * 3
    assert [set_data["position"] for set_data in sets] == [0, 1, 2, 3, 4]


def test_start_template_without_exercises_creates_workout_without_sets(client, alice):
    template = create_template(alice)

    response = start(client, alice, template.pk)

    assert response.status_code == 201
    assert response.json()["sets"] == []


def test_start_refuses_other_user_template(client, alice, bob, bench_press):
    template = create_template(bob, lines=[(bench_press, 3)])

    response = start(client, alice, template.pk)

    assert response.status_code == 404
    assert not Workout.objects.exists()


def test_start_unknown_template_returns_404(client, alice):
    response = start(client, alice, 999999)

    assert response.status_code == 404


def test_start_saves_all_sets_in_one_query(client, alice, bench_press, fly):
    template = create_template(alice, lines=[(bench_press, 4), (fly, 3)])

    with CaptureQueriesContext(connection) as queries:
        response = start(client, alice, template.pk)

    assert response.status_code == 201
    inserts = [query for query in queries.captured_queries if query["sql"].startswith("INSERT")]
    assert len(inserts) == 2


def test_empty_set_can_be_filled_with_patch(client, alice, bench_press):
    template = create_template(alice, lines=[(bench_press, 2)])
    workout = start(client, alice, template.pk).json()
    first, second = workout["sets"]
    sets = [{"id": first["id"], "reps": 8, "weight": 80.0, "charge_index": 2}, {"id": second["id"]}]

    response = client.patch(
        reverse("workout-detail", args=[workout["id"]]),
        data={"sets": sets},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 200
    filled, empty = response.json()["sets"]
    assert (filled["reps"], filled["weight"], filled["charge_index"]) == (8, 80.0, 2)
    assert (empty["reps"], empty["weight"], empty["charge_index"]) == (None, None, None)


def test_start_copies_previous_values_by_rank(client, alice, bench_press):
    last = create_workout(alice)
    add_set(last, bench_press, position=0, reps=8, weight=80.0, charge_index=2)
    add_set(last, bench_press, position=1, reps=7, weight=80.0, charge_index=1)
    template = create_template(alice, lines=[(bench_press, 3)])

    response = start(client, alice, template.pk)

    assert [previous_values(set_data) for set_data in response.json()["sets"]] == [
        (8, 80.0, 2),
        (7, 80.0, 1),
        (None, None, None),
    ]


def test_start_previous_values_ignore_warmups(client, alice, bench_press):
    last = create_workout(alice)
    add_set(last, bench_press, position=0, reps=12, weight=40.0, is_warmup=True)
    add_set(last, bench_press, position=1, reps=8, weight=80.0)
    template = create_template(alice, lines=[(bench_press, 1)])

    response = start(client, alice, template.pk)

    [set_data] = response.json()["sets"]
    assert previous_values(set_data) == (8, 80.0, 2)


def test_start_previous_values_come_from_most_recent_workout(client, alice, bench_press):
    add_set(create_workout(alice, days_ago=7), bench_press, position=0, reps=10, weight=70.0)
    add_set(create_workout(alice, days_ago=2), bench_press, position=0, reps=8, weight=80.0)
    template = create_template(alice, lines=[(bench_press, 1)])

    response = start(client, alice, template.pk)

    [set_data] = response.json()["sets"]
    assert previous_values(set_data) == (8, 80.0, 2)


def test_start_previous_values_skip_workouts_without_filled_sets(client, alice, bench_press):
    add_set(create_workout(alice, days_ago=7), bench_press, position=0, reps=8, weight=80.0)
    unfinished = create_workout(alice, days_ago=1)
    Set.objects.create(workout=unfinished, exercise=bench_press, position=0, is_warmup=False)
    template = create_template(alice, lines=[(bench_press, 1)])

    response = start(client, alice, template.pk)

    [set_data] = response.json()["sets"]
    assert previous_values(set_data) == (8, 80.0, 2)


def test_start_previous_values_ignore_deleted_workouts(client, alice, bench_press):
    add_set(create_workout(alice, days_ago=7), bench_press, position=0, reps=8, weight=80.0)
    deleted = create_workout(alice, days_ago=1, activate=False)
    add_set(deleted, bench_press, position=0, reps=5, weight=90.0)
    template = create_template(alice, lines=[(bench_press, 1)])

    response = start(client, alice, template.pk)

    [set_data] = response.json()["sets"]
    assert previous_values(set_data) == (8, 80.0, 2)


def test_start_previous_values_ignore_other_users(client, alice, bob, bench_press):
    add_set(create_workout(bob), bench_press, position=0, reps=8, weight=80.0)
    template = create_template(alice, lines=[(bench_press, 1)])

    response = start(client, alice, template.pk)

    [set_data] = response.json()["sets"]
    assert previous_values(set_data) == (None, None, None)


def test_start_previous_values_are_per_exercise(client, alice, bench_press, fly):
    last = create_workout(alice)
    add_set(last, fly, position=0, reps=12, weight=14.0)
    add_set(last, bench_press, position=1, reps=8, weight=80.0)
    template = create_template(alice, lines=[(bench_press, 1), (fly, 1)])

    response = start(client, alice, template.pk)

    bench_set, fly_set = response.json()["sets"]
    assert previous_values(bench_set) == (8, 80.0, 2)
    assert previous_values(fly_set) == (12, 14.0, 2)


def test_previous_values_are_read_only(client, alice, bench_press):
    template = create_template(alice, lines=[(bench_press, 1)])
    workout = start(client, alice, template.pk).json()
    [set_data] = workout["sets"]

    response = client.patch(
        reverse("workout-detail", args=[workout["id"]]),
        data={"sets": [{"id": set_data["id"], "previous_reps": 99, "previous_weight": 99.0}]},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 200
    [updated] = response.json()["sets"]
    assert previous_values(updated) == (None, None, None)

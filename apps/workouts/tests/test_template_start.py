import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from apps.users.models import User
from apps.workouts.models import Exercise, MuscleGroup, Template, TemplateExercise, Workout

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

import pytest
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
def bench_press(db):
    chest = MuscleGroup.objects.create(name="Pectoraux")
    return Exercise.objects.create(name="Développé couché", muscle_group=chest)


def auth(user):
    return {"Authorization": f"Bearer {AccessToken.for_user(user)}"}


def create_workout(user, name="Push"):
    return Workout.objects.create(date=timezone.now(), user=user, activate=True, name=name)


def create_set(workout, exercise, reps=10, weight=40.0, position=0):
    return Set.objects.create(
        reps=reps,
        weight=weight,
        charge_index=1,
        exercise=exercise,
        workout=workout,
        position=position,
    )


@pytest.mark.django_db
def test_workouts_requires_token(client):
    response = client.get(reverse("workout-list"))

    assert response.status_code == 401


def test_workouts_returns_empty_list_without_workouts(client, alice):
    response = client.get(reverse("workout-list"), headers=auth(alice))

    assert response.status_code == 200
    assert response.json()["results"] == []


def test_workouts_returns_only_own_workouts(client, alice, bob):
    create_workout(alice, name="Push")
    create_workout(bob, name="Pull")

    response = client.get(reverse("workout-list"), headers=auth(alice))

    assert response.status_code == 200
    assert [workout["name"] for workout in response.json()["results"]] == ["Push"]


def test_workout_includes_its_sets(client, alice, bench_press):
    push = create_workout(alice, name="Push")
    create_workout(alice, name="Pull")
    Set.objects.create(reps=10, weight=40.0, charge_index=3, exercise=bench_press, workout=push)
    Set.objects.create(
        reps=8, weight=60.0, charge_index=2, is_warmup=False, exercise=bench_press, workout=push
    )

    response = client.get(reverse("workout-list"), headers=auth(alice))

    workouts = {workout["name"]: workout for workout in response.json()["results"]}
    assert sorted(s["reps"] for s in workouts["Push"]["sets"]) == [8, 10]
    assert {s["exercise_name"] for s in workouts["Push"]["sets"]} == {"Développé couché"}
    assert workouts["Pull"]["sets"] == []


def test_models_display_their_name(alice, bench_press):
    template = Template.objects.create(name="Haut du corps", user=alice)
    template_exercise = TemplateExercise.objects.create(
        template=template,
        exercise=bench_press,
        set_amount=4,
        min_rep_amount=6,
        max_rep_amount=10,
    )

    assert str(bench_press.muscle_group) == "Pectoraux"
    assert str(bench_press) == "Développé couché"
    assert str(template) == "Haut du corps"
    assert str(template_exercise) == "Développé couché"
    assert str(create_workout(alice, name="Push")) == "Push"


def patch_workout(client, user, workout, data):
    return client.patch(
        reverse("workout-detail", args=[workout.pk]),
        data=data,
        content_type="application/json",
        headers=auth(user),
    )


def test_update_changes_own_workout(client, alice):
    workout = create_workout(alice, name="Push")

    response = patch_workout(client, alice, workout, {"name": "Push lourd"})

    assert response.status_code == 200
    assert response.json()["name"] == "Push lourd"
    workout.refresh_from_db()
    assert workout.name == "Push lourd"
    assert workout.activate is True


def test_update_refuses_other_user_workout(client, alice, bob):
    workout = create_workout(bob, name="Pull")

    response = patch_workout(client, alice, workout, {"name": "Piraté"})

    assert response.status_code == 404
    workout.refresh_from_db()
    assert workout.name == "Pull"


def test_update_cannot_change_owner(client, alice, bob):
    workout = create_workout(alice)

    response = patch_workout(client, alice, workout, {"user": bob.pk})

    assert response.status_code == 200
    workout.refresh_from_db()
    assert workout.user == alice


def test_create_workout_belongs_to_connected_user(client, alice, bench_press):
    data = {
        "date": "2026-12-01T18:00:00Z",
        "activate": True,
        "name": "Push",
        "sets": [{"reps": 10, "weight": 40.0, "charge_index": 1, "exercise": bench_press.pk}],
    }

    response = client.post(
        reverse("workout-list"), data=data, content_type="application/json", headers=auth(alice)
    )

    assert response.status_code == 201
    workout = Workout.objects.get(pk=response.json()["id"])
    assert workout.user == alice
    assert workout.sets.count() == 1


def test_create_accepts_empty_set(client, alice, bench_press):
    empty_set = {"reps": None, "weight": None, "charge_index": None, "exercise": bench_press.pk}
    data = {"date": "2026-12-01T18:00:00Z", "name": "Push", "sets": [empty_set]}

    response = client.post(
        reverse("workout-list"), data=data, content_type="application/json", headers=auth(alice)
    )

    assert response.status_code == 201
    [created] = response.json()["sets"]
    assert (created["reps"], created["weight"], created["charge_index"]) == (None, None, None)


def test_create_refuses_set_with_id(client, alice, bench_press):
    existing = create_set(create_workout(alice), bench_press)
    new_set = {"reps": 10, "weight": 40.0, "charge_index": 1, "exercise": bench_press.pk}
    data = {
        "date": "2026-12-01T18:00:00Z",
        "activate": True,
        "name": "Push",
        "sets": [{"id": existing.pk, **new_set}],
    }

    response = client.post(
        reverse("workout-list"), data=data, content_type="application/json", headers=auth(alice)
    )

    assert response.status_code == 400
    assert Workout.objects.filter(user=alice).count() == 1


def test_update_without_sets_keeps_sets(client, alice, bench_press):
    workout = create_workout(alice)
    create_set(workout, bench_press)

    response = patch_workout(client, alice, workout, {"name": "Push lourd"})

    assert response.status_code == 200
    assert workout.sets.count() == 1


def test_update_changes_only_sent_fields_of_existing_set(client, alice, bench_press):
    workout = create_workout(alice)
    workout_set = create_set(workout, bench_press, reps=10, weight=40.0)

    response = patch_workout(client, alice, workout, {"sets": [{"id": workout_set.pk, "reps": 12}]})

    assert response.status_code == 200
    workout_set.refresh_from_db()
    assert workout_set.reps == 12
    assert workout_set.weight == 40.0


def test_update_creates_set_without_id(client, alice, bench_press):
    workout = create_workout(alice)
    existing = create_set(workout, bench_press)
    new_set = {"reps": 6, "weight": 60.0, "charge_index": 2, "exercise": bench_press.pk}

    response = patch_workout(client, alice, workout, {"sets": [{"id": existing.pk}, new_set]})

    assert response.status_code == 200
    assert workout.sets.count() == 2
    assert workout.sets.filter(reps=6, weight=60.0).exists()


def test_update_deletes_sets_missing_from_list(client, alice, bench_press):
    workout = create_workout(alice)
    kept = create_set(workout, bench_press)
    removed = create_set(workout, bench_press)

    response = patch_workout(client, alice, workout, {"sets": [{"id": kept.pk}]})

    assert response.status_code == 200
    assert list(workout.sets.values_list("pk", flat=True)) == [kept.pk]
    assert not Set.objects.filter(pk=removed.pk).exists()


def test_update_with_empty_sets_deletes_all_sets(client, alice, bench_press):
    workout = create_workout(alice)
    create_set(workout, bench_press)
    create_set(workout, bench_press)

    response = patch_workout(client, alice, workout, {"sets": []})

    assert response.status_code == 200
    assert workout.sets.count() == 0


def test_update_refuses_set_of_other_user(client, alice, bob, bench_press):
    workout = create_workout(alice)
    own_set = create_set(workout, bench_press)
    bob_set = create_set(create_workout(bob), bench_press, reps=5)
    data = {"sets": [{"id": own_set.pk}, {"id": bob_set.pk, "reps": 1}]}

    response = patch_workout(client, alice, workout, data)

    assert response.status_code == 400
    bob_set.refresh_from_db()
    assert bob_set.reps == 5
    assert workout.sets.count() == 1


def test_update_refuses_incomplete_new_set(client, alice, bench_press):
    workout = create_workout(alice)
    create_set(workout, bench_press)

    response = patch_workout(client, alice, workout, {"sets": [{"reps": 6}]})

    assert response.status_code == 400
    assert sorted(response.json()["sets"]["0"]) == ["charge_index", "exercise", "weight"]
    assert workout.sets.count() == 1


def test_create_workout_is_active_without_sending_activate(client, alice):
    data = {"date": "2026-12-01T18:00:00Z", "name": "Push", "sets": []}

    response = client.post(
        reverse("workout-list"), data=data, content_type="application/json", headers=auth(alice)
    )

    assert response.status_code == 201
    workout = Workout.objects.get(pk=response.json()["id"])
    assert workout.activate is True


def test_update_cannot_deactivate_workout(client, alice):
    workout = create_workout(alice)

    response = patch_workout(client, alice, workout, {"activate": False})

    assert response.status_code == 200
    workout.refresh_from_db()
    assert workout.activate is True


def post_workout(client, user, data):
    return client.post(
        reverse("workout-list"), data=data, content_type="application/json", headers=auth(user)
    )


def test_create_accepts_own_template(client, alice):
    template = Template.objects.create(name="Haut du corps", user=alice)
    data = {"date": "2026-12-01T18:00:00Z", "name": "Push", "sets": [], "template": template.pk}

    response = post_workout(client, alice, data)

    assert response.status_code == 201
    assert Workout.objects.get(pk=response.json()["id"]).template == template


def test_create_refuses_template_of_other_user(client, alice, bob):
    bob_template = Template.objects.create(name="Bas du corps", user=bob)
    data = {"date": "2026-12-01T18:00:00Z", "name": "Push", "sets": [], "template": bob_template.pk}

    response = post_workout(client, alice, data)

    assert response.status_code == 400
    assert "template" in response.json()
    assert not Workout.objects.filter(user=alice).exists()


def test_update_refuses_template_of_other_user(client, alice, bob):
    workout = create_workout(alice)
    bob_template = Template.objects.create(name="Bas du corps", user=bob)

    response = patch_workout(client, alice, workout, {"template": bob_template.pk})

    assert response.status_code == 400
    workout.refresh_from_db()
    assert workout.template is None


def test_update_can_remove_template(client, alice):
    template = Template.objects.create(name="Haut du corps", user=alice)
    workout = Workout.objects.create(
        date=timezone.now(), user=alice, template=template, name="Push"
    )

    response = patch_workout(client, alice, workout, {"template": None})

    assert response.status_code == 200
    workout.refresh_from_db()
    assert workout.template is None


def test_workout_detail_lists_sets_by_position(client, alice, bench_press):
    workout = create_workout(alice)
    second = create_set(workout, bench_press, reps=8, position=1)
    first = create_set(workout, bench_press, reps=10, position=0)

    response = client.get(reverse("workout-detail", args=[workout.pk]), headers=auth(alice))

    assert response.status_code == 200
    sets = [(s["id"], s["position"]) for s in response.json()["sets"]]
    assert sets == [(first.pk, 0), (second.pk, 1)]


def test_create_workout_saves_sets_in_sent_order(client, alice, bench_press):
    data = {
        "name": "Push",
        "date": "2026-12-04T18:30:00Z",
        "sets": [
            {"reps": 10, "weight": 40.0, "charge_index": 2, "exercise": bench_press.pk},
            {"reps": 8, "weight": 60.0, "charge_index": 1, "exercise": bench_press.pk},
        ],
    }

    response = client.post(
        reverse("workout-list"), data=data, content_type="application/json", headers=auth(alice)
    )

    assert response.status_code == 201
    workout = Workout.objects.get(pk=response.json()["id"])
    assert [(s.reps, s.position) for s in workout.sets.all()] == [(10, 0), (8, 1)]


def test_update_sets_follow_the_new_order(client, alice, bench_press):
    workout = create_workout(alice)
    first = create_set(workout, bench_press, position=0)
    second = create_set(workout, bench_press, position=1)

    response = client.patch(
        reverse("workout-detail", args=[workout.pk]),
        data={"sets": [{"id": second.pk}, {"id": first.pk}]},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 200
    assert [s.pk for s in workout.sets.all()] == [second.pk, first.pk]


def test_create_workout_accepts_name_of_100_characters(client, alice):
    data = {"date": "2026-12-01T18:00:00Z", "name": "x" * 100, "sets": []}

    response = client.post(
        reverse("workout-list"), data=data, content_type="application/json", headers=auth(alice)
    )

    assert response.status_code == 201


def test_create_workout_refuses_name_over_100_characters(client, alice):
    data = {"date": "2026-12-01T18:00:00Z", "name": "x" * 101, "sets": []}

    response = client.post(
        reverse("workout-list"), data=data, content_type="application/json", headers=auth(alice)
    )

    assert response.status_code == 400
    assert "name" in response.json()
    assert not Workout.objects.exists()


def test_update_refuses_name_over_100_characters(client, alice):
    workout = create_workout(alice, name="Push")

    response = patch_workout(client, alice, workout, {"name": "x" * 101})

    assert response.status_code == 400
    assert "name" in response.json()
    workout.refresh_from_db()
    assert workout.name == "Push"

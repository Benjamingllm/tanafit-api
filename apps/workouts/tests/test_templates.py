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
    return Exercise.objects.create(name="Écarté couché", muscle_group=chest)


def auth(user):
    return {"Authorization": f"Bearer {AccessToken.for_user(user)}"}


def add_line(template, exercise, position, set_amount=3, min_reps=8, max_reps=12):
    return TemplateExercise.objects.create(
        template=template,
        exercise=exercise,
        position=position,
        set_amount=set_amount,
        min_rep_amount=min_reps,
        max_rep_amount=max_reps,
    )


def line_data(exercise, set_amount=3, min_reps=8, max_reps=12):
    return {
        "exercise": exercise.pk,
        "set_amount": set_amount,
        "min_rep_amount": min_reps,
        "max_rep_amount": max_reps,
    }


@pytest.mark.django_db
def test_templates_requires_token(client):
    response = client.get(reverse("template-list"))

    assert response.status_code == 401


def test_templates_returns_only_own_templates(client, alice, bob):
    Template.objects.create(name="Haut du corps", user=alice)
    Template.objects.create(name="Bas du corps", user=bob)

    response = client.get(reverse("template-list"), headers=auth(alice))

    assert response.status_code == 200
    assert [template["name"] for template in response.json()["results"]] == ["Haut du corps"]


def test_template_detail_hides_owner(client, alice):
    template = Template.objects.create(name="Haut du corps", user=alice)

    response = client.get(reverse("template-detail", args=[template.pk]), headers=auth(alice))

    assert response.status_code == 200
    assert response.json() == {"id": template.pk, "name": "Haut du corps", "exercises": []}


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


def test_template_detail_lists_its_exercises_by_position(client, alice, bench_press, fly):
    template = Template.objects.create(name="Pecs", user=alice)
    second = add_line(template, fly, position=1)
    first = add_line(template, bench_press, position=0, set_amount=4, min_reps=6, max_reps=10)

    response = client.get(reverse("template-detail", args=[template.pk]), headers=auth(alice))

    assert response.status_code == 200
    assert response.json()["exercises"] == [
        {
            "id": first.pk,
            "exercise": bench_press.pk,
            "exercise_name": "Développé couché",
            "set_amount": 4,
            "min_rep_amount": 6,
            "max_rep_amount": 10,
            "position": 0,
        },
        {
            "id": second.pk,
            "exercise": fly.pk,
            "exercise_name": "Écarté couché",
            "set_amount": 3,
            "min_rep_amount": 8,
            "max_rep_amount": 12,
            "position": 1,
        },
    ]


def test_create_template_saves_exercises_in_sent_order(client, alice, bench_press, fly):
    response = client.post(
        reverse("template-list"),
        data={"name": "Pecs", "exercises": [line_data(fly), line_data(bench_press)]},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 201
    template = Template.objects.get(pk=response.json()["id"])
    lines = [(line.exercise, line.position) for line in template.exercises.all()]
    assert lines == [(fly, 0), (bench_press, 1)]


def test_create_template_refuses_existing_line(client, alice, bench_press):
    other = Template.objects.create(name="Autre", user=alice)
    line = add_line(other, bench_press, position=0)

    response = client.post(
        reverse("template-list"),
        data={"name": "Copie", "exercises": [{"id": line.pk, **line_data(bench_press)}]},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 400
    assert "exercises" in response.json()
    assert not Template.objects.filter(name="Copie").exists()


def test_create_template_refuses_min_reps_above_max(client, alice, bench_press):
    response = client.post(
        reverse("template-list"),
        data={"name": "Pecs", "exercises": [line_data(bench_press, min_reps=12, max_reps=8)]},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 400
    assert not Template.objects.exists()


@pytest.mark.parametrize("field", ["set_amount", "min_rep_amount", "max_rep_amount"])
def test_create_template_refuses_zero(client, alice, bench_press, field):
    line = {**line_data(bench_press), field: 0}

    response = client.post(
        reverse("template-list"),
        data={"name": "Pecs", "exercises": [line]},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 400
    assert not Template.objects.exists()


def test_patch_refuses_new_line_without_all_fields(client, alice, bench_press):
    template = Template.objects.create(name="Pecs", user=alice)

    response = client.patch(
        reverse("template-detail", args=[template.pk]),
        data={"exercises": [{"exercise": bench_press.pk, "set_amount": 3}]},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 400
    assert not template.exercises.exists()


def test_patch_exercises_replaces_the_list(client, alice, bench_press, fly):
    template = Template.objects.create(name="Pecs", user=alice)
    removed = add_line(template, bench_press, position=0)
    kept = add_line(template, fly, position=1, set_amount=3)

    response = client.patch(
        reverse("template-detail", args=[template.pk]),
        data={"exercises": [{"id": kept.pk, "set_amount": 5}, line_data(bench_press, 2)]},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 200
    assert not TemplateExercise.objects.filter(pk=removed.pk).exists()
    first, second = template.exercises.all()
    assert (first.pk, first.set_amount, first.position) == (kept.pk, 5, 0)
    assert (second.exercise, second.set_amount, second.position) == (bench_press, 2, 1)


def test_patch_exercises_follows_the_new_order(client, alice, bench_press, fly):
    template = Template.objects.create(name="Pecs", user=alice)
    first = add_line(template, bench_press, position=0)
    second = add_line(template, fly, position=1)

    response = client.patch(
        reverse("template-detail", args=[template.pk]),
        data={"exercises": [{"id": second.pk}, {"id": first.pk}]},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 200
    assert [line.pk for line in template.exercises.all()] == [second.pk, first.pk]


def test_patch_without_exercises_keeps_lines(client, alice, bench_press):
    template = Template.objects.create(name="Pecs", user=alice)
    line = add_line(template, bench_press, position=0)

    response = client.patch(
        reverse("template-detail", args=[template.pk]),
        data={"name": "Pecs lourd"},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 200
    assert list(template.exercises.all()) == [line]


def test_patch_refuses_line_of_another_template(client, alice, bench_press):
    template = Template.objects.create(name="Pecs", user=alice)
    other = Template.objects.create(name="Autre", user=alice)
    line = add_line(other, bench_press, position=0, set_amount=3)

    response = client.patch(
        reverse("template-detail", args=[template.pk]),
        data={"exercises": [{"id": line.pk, "set_amount": 9}]},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 400
    line.refresh_from_db()
    assert (line.template, line.set_amount) == (other, 3)


def test_template_list_queries_do_not_grow_with_templates(client, alice, bench_press):
    def count_list_queries():
        with CaptureQueriesContext(connection) as queries:
            response = client.get(reverse("template-list"), headers=auth(alice))
        assert response.status_code == 200
        return len(queries)

    add_line(Template.objects.create(name="Pecs", user=alice), bench_press, position=0)
    with_one_template = count_list_queries()
    for name in ["Dos", "Jambes"]:
        add_line(Template.objects.create(name=name, user=alice), bench_press, position=0)

    assert count_list_queries() == with_one_template


def test_create_template_accepts_name_of_100_characters(client, alice):
    response = client.post(
        reverse("template-list"),
        data={"name": "x" * 100},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 201


def test_create_template_refuses_name_over_100_characters(client, alice):
    response = client.post(
        reverse("template-list"),
        data={"name": "x" * 101},
        content_type="application/json",
        headers=auth(alice),
    )

    assert response.status_code == 400
    assert "name" in response.json()
    assert not Template.objects.exists()

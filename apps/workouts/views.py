from django.conf import settings
from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.core.viewsets import OwnedModelViewSet

from .models import Exercise, MuscleGroup, Set, Template, Workout
from .serializers import (
    ExerciseHistorySerializer,
    ExerciseSerializer,
    MuscleGroupSerializer,
    TemplateSerializer,
    WorkoutSerializer,
)


class WorkoutViewSet(OwnedModelViewSet):
    queryset = Workout.objects.all()
    serializer_class = WorkoutSerializer
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        in_trash = self.action in ["deleted", "restore"]
        return (
            super()
            .get_queryset()
            .filter(activate=not in_trash)
            .prefetch_related("sets__exercise")
            .order_by("-date", "-id")
        )

    def perform_destroy(self, instance):
        instance.activate = False
        instance.save()
        inactive_workouts = Workout.objects.filter(user=self.request.user, activate=False)
        inactive_workouts = inactive_workouts.order_by("-date")
        inactive_workouts = inactive_workouts[settings.MAX_INACTIVE_WORKOUTS :]
        for workout in inactive_workouts:
            workout.delete()

    @action(detail=False, methods=["GET"])
    def deleted(self, request):
        return self.list(request)

    @action(detail=True, methods=["POST"])
    def restore(self, request, pk=None):
        workout = self.get_object()
        workout.activate = True
        workout.save()
        return Response(self.get_serializer(workout).data)


class MuscleGroupViewSet(ReadOnlyModelViewSet):
    queryset = MuscleGroup.objects.order_by("name", "id")
    serializer_class = MuscleGroupSerializer


class ExerciseViewSet(ReadOnlyModelViewSet):
    queryset = Exercise.objects.order_by("name", "id")
    serializer_class = ExerciseSerializer

    @action(detail=True, methods=["GET"], serializer_class=ExerciseHistorySerializer)
    def history(self, request, pk=None):
        exercise = self.get_object()
        exercise_sets = Set.objects.filter(exercise=exercise, reps__isnull=False).order_by(
            "position", "id"
        )
        workouts = (
            Workout.objects.filter(
                user=request.user, activate=True, sets__exercise=exercise, sets__reps__isnull=False
            )
            .distinct()
            .prefetch_related(Prefetch("sets", queryset=exercise_sets))
            .order_by("-date", "-id")
        )
        page = self.paginate_queryset(workouts)
        serializer = self.get_serializer(page, many=True)
        return self.get_paginated_response(serializer.data)


def create_workout_from_template(template, user):
    with transaction.atomic():
        workout = Workout.objects.create(
            user=user,
            template=template,
            name=template.name,
            date=timezone.now(),
        )
        Set.objects.bulk_create(empty_sets(workout, template))
    return workout


def empty_sets(workout, template):
    sets = []
    for template_exercise in template.exercises.all():
        previous = previous_sets(workout.user, template_exercise.exercise)
        for rank in range(template_exercise.set_amount):
            before = previous[rank] if rank < len(previous) else None
            sets.append(
                Set(
                    workout=workout,
                    exercise=template_exercise.exercise,
                    position=len(sets),
                    is_warmup=False,
                    previous_reps=before.reps if before else None,
                    previous_weight=before.weight if before else None,
                    previous_charge_index=before.charge_index if before else None,
                )
            )
    return sets


def previous_sets(user, exercise):
    last_workout = (
        Workout.objects.filter(
            user=user,
            activate=True,
            sets__exercise=exercise,
            sets__reps__isnull=False,
            sets__is_warmup=False,
        )
        .order_by("-date", "-id")
        .first()
    )
    if last_workout is None:
        return []
    return list(
        last_workout.sets.filter(exercise=exercise, reps__isnull=False, is_warmup=False).order_by(
            "position", "id"
        )
    )


class TemplateViewSet(OwnedModelViewSet):
    queryset = Template.objects.all()
    serializer_class = TemplateSerializer
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        return super().get_queryset().prefetch_related("exercises__exercise").order_by("name", "id")

    @action(detail=True, methods=["POST"], serializer_class=WorkoutSerializer)
    def start(self, request, pk=None):
        workout = create_workout_from_template(self.get_object(), request.user)
        serializer = self.get_serializer(workout)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

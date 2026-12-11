from django.conf import settings
from django.db.models import Prefetch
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
        exercise_sets = Set.objects.filter(exercise=exercise).order_by("position", "id")
        workouts = (
            Workout.objects.filter(user=request.user, activate=True, sets__exercise=exercise)
            .distinct()
            .prefetch_related(Prefetch("sets", queryset=exercise_sets))
            .order_by("-date", "-id")
        )
        page = self.paginate_queryset(workouts)
        serializer = self.get_serializer(page, many=True)
        return self.get_paginated_response(serializer.data)


class TemplateViewSet(OwnedModelViewSet):
    queryset = Template.objects.all()
    serializer_class = TemplateSerializer
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        return super().get_queryset().prefetch_related("exercises__exercise").order_by("name", "id")

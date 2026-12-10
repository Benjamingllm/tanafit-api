from django.conf import settings
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.core.viewsets import OwnedModelViewSet

from .models import Exercise, MuscleGroup, Template, Workout
from .serializers import (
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


class TemplateViewSet(OwnedModelViewSet):
    queryset = Template.objects.all()
    serializer_class = TemplateSerializer
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        return super().get_queryset().prefetch_related("exercises__exercise").order_by("name", "id")

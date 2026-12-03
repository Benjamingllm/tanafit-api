from django.conf import settings

from apps.core.viewsets import OwnedModelViewSet

from .models import Workout
from .serializers import WorkoutSerializer


class WorkoutViewSet(OwnedModelViewSet):
    queryset = Workout.objects.all()
    serializer_class = WorkoutSerializer
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .filter(activate=True)
            .prefetch_related("sets__exercise")
            .order_by("-date")
        )

    def perform_destroy(self, instance):
        instance.activate = False
        instance.save()
        inactive_workouts = Workout.objects.filter(user=self.request.user, activate=False)
        inactive_workouts = inactive_workouts.order_by("-date")
        inactive_workouts = inactive_workouts[settings.MAX_INACTIVE_WORKOUTS :]
        for workout in inactive_workouts:
            workout.delete()

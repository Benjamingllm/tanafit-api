from rest_framework.routers import SimpleRouter

from .views import ExerciseViewSet, MuscleGroupViewSet, WorkoutViewSet

router = SimpleRouter()
router.register("workouts", WorkoutViewSet)
router.register("muscle-groups", MuscleGroupViewSet)
router.register("exercises", ExerciseViewSet)

urlpatterns = router.urls

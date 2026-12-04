from rest_framework.routers import SimpleRouter

from .views import WorkoutViewSet

router = SimpleRouter()
router.register("workouts/", WorkoutViewSet)

urlpatterns = router.urls

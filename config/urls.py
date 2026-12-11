"""Routes principales de tanafit-api."""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path

# Le nom de l'environnement dans l'admin, pour ne pas confondre le staging et la production.
admin.site.site_header = f"Tanafit · {settings.ENVIRONMENT}"
admin.site.site_title = f"Tanafit · {settings.ENVIRONMENT}"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.core.urls")),
    path("api/auth/", include("apps.users.urls")),
    path("api/", include("apps.workouts.urls")),
]

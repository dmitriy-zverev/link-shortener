from django.contrib import admin
from django.urls import path, include

from django.conf import settings
from django.conf.urls.static import static

from rest_framework import routers

from users.views import (
    UserViewSet, )

from core.views import (
    LinkViewSet, )

router = routers.DefaultRouter()
router.register(r'users', UserViewSet, basename='users')
router.register(r'links', LinkViewSet, basename='links')

urlpatterns = [
    path('api/', include(router.urls)),
    path('', include('djoser.urls')),
    path('auth/', include('djoser.urls.authtoken')),
    path('admin/', admin.site.urls),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL,
                          document_root=settings.MEDIA_ROOT)

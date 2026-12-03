from django.contrib import admin
from django.urls import path, re_path, include

from django.conf import settings
from django.conf.urls.static import static

from rest_framework import routers

from users.views import (
    UserViewSet, )

from core.views import (
    LinkViewSet, health, redirect_link, )

router = routers.DefaultRouter()
router.register(r'users', UserViewSet, basename='users')
router.register(r'links', LinkViewSet, basename='links')

urlpatterns = [
    # Health sits before the root catch-all so no Short Code can shadow it.
    path('health/', health),
    path('health', health),
    path('ui/', include('core.ui_urls')),
    path('api/', include(router.urls)),
    path('', include('djoser.urls')),
    path('auth/', include('djoser.urls.authtoken')),
    path('admin/', admin.site.urls),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL,
                          document_root=settings.MEDIA_ROOT)

# The Short Link redirect sits at the root and is checked last, so the
# reserved prefixes above keep their own views.
urlpatterns += [
    re_path(r'^(?P<short_code>[A-Za-z0-9_-]{1,11})$', redirect_link),
]

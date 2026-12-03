from django.urls import path

from .ui_views import (
    UiLoginView, UiLogoutView, dashboard, register, retire_link, )

urlpatterns = [
    path('', dashboard, name='ui-dashboard'),
    path('login/', UiLoginView.as_view(), name='ui-login'),
    path('logout/', UiLogoutView.as_view(), name='ui-logout'),
    path('register/', register, name='ui-register'),
    path('<str:short_code>/retire/', retire_link, name='ui-retire'),
]

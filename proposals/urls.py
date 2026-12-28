"""URL routes for the ScopeLock proposals application."""

from django.contrib.auth.views import LogoutView
from django.urls import path

from proposals import views

urlpatterns = [
    path("", views.home_view, name="home"),
    path("favicon.ico", views.favicon_view, name="favicon"),
    path("health/", views.health_view, name="health"),
    path("login/", views.CustomLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("requests/<int:pk>/edit/", views.edit_request_view, name="edit_request"),
    path("requests/<int:pk>/publish/", views.publish_request_view, name="publish_request"),
    path("requests/<int:pk>/delete/", views.delete_request_view, name="delete_request"),
    path("approve/<str:token>/", views.approval_view, name="approval"),
]

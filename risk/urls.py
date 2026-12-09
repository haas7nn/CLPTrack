"""Addresses for the daily job and the score settings page."""
from django.urls import path

from . import views

urlpatterns = [
    path("tasks/daily/", views.run_daily, name="run_daily"),
    path("tasks/test-email/", views.test_email, name="test_email"),
    path("score-settings/", views.score_settings, name="score_settings"),
]

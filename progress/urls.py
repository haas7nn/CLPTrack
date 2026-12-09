"""Addresses for uploads, downloads, meetings, actions, feedback and the printable report."""
from django.urls import path

from . import views

urlpatterns = [
    path("submissions/<int:submission_id>/download/", views.download, name="download"),
    path("deliverables/<int:deliverable_id>/submit/", views.submit, name="submit"),
    path("meetings/", views.meetings, name="meetings"),
    path("actions/<int:action_id>/done/", views.mark_done, name="mark_done"),
    path("feedback/<int:feedback_id>/addressed/", views.mark_addressed, name="mark_addressed"),
    path("meetings/<int:meeting_id>/review/", views.review_meeting, name="review_meeting"),
    path("students/<int:student_id>/", views.student_detail, name="student_detail"),
    path("students/<int:student_id>/report/", views.student_report, name="student_report"),
]

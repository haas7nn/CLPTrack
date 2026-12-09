"""Works out today's risk score for every student and saves it.

Run with:  python manage.py score_students
The host runs this once a day. Running it twice on the same day just updates today's row.
"""
from django.core.management.base import BaseCommand

from accounts.models import User
from risk import scoring


class Command(BaseCommand):
    """python manage.py score_students: works out and saves today's score for every student."""
    help = "Calculate and save today's risk score for every student"

    def handle(self, *args, **options):
        students = list(User.objects.filter(role=User.Role.STUDENT))
        results = scoring.save_many(students)   # every student from a handful of queries, not a few per student
        for student in students:
            result = results[student.id]
            self.stdout.write(f"{student.get_full_name() or student.username}: {result['score']} {result['status']}")

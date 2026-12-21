"""Tests for the emails: the right people get them, and never twice."""
from datetime import timedelta

from django.core import mail
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from notifications import emails
from notifications.models import NotificationLog
from progress.models import Deliverable
from risk.models import RiskScore


class EmailTests(TestCase):
    def setUp(self):
        self.supervisor = User.objects.create_user("sup", role="supervisor", password="x", email="sup@example.com")
        self.student = User.objects.create_user("stu", role="student", password="x", email="stu@example.com",
                                                supervisor=self.supervisor, first_name="Zahra")

    def test_reminder_goes_out_three_days_before_and_only_once(self):
        now = timezone.now()
        Deliverable.objects.create(title="Reflection 2", order=3, due_at=now + timedelta(days=3, hours=2))
        self.assertEqual(emails.send_deadline_reminders(now), 1)
        self.assertEqual(emails.send_deadline_reminders(now), 0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Reflection 2", mail.outbox[0].subject)
        self.assertEqual(mail.outbox[0].to, ["stu@example.com"])
        self.assertEqual(NotificationLog.objects.count(), 1)

    def test_no_reminder_when_the_deadline_is_far_away(self):
        Deliverable.objects.create(title="Thesis", order=8, due_at=timezone.now() + timedelta(days=40))
        self.assertEqual(emails.send_deadline_reminders(), 0)

    def test_supervisor_is_alerted_when_a_student_turns_red(self):
        today = timezone.localdate()
        RiskScore.objects.create(student=self.student, scored_on=today - timedelta(days=1), score=10, status="green")
        RiskScore.objects.create(student=self.student, scored_on=today, score=65, status="red",
                                 breakdown={"overdue": {"points": 35}})
        self.assertEqual(emails.send_status_alerts(today), 1)
        self.assertEqual(mail.outbox[0].to, ["sup@example.com"])
        self.assertIn("Zahra", mail.outbox[0].subject)
        self.assertEqual(emails.send_status_alerts(today), 0)  # not twice

    def test_no_alert_when_the_colour_did_not_change(self):
        today = timezone.localdate()
        RiskScore.objects.create(student=self.student, scored_on=today - timedelta(days=1), score=40, status="amber")
        RiskScore.objects.create(student=self.student, scored_on=today, score=45, status="amber")
        self.assertEqual(emails.send_status_alerts(today), 0)


class BrevoBackendTests(TestCase):
    def test_one_request_per_message_with_sender_and_recipient(self):
        from unittest import mock
        from django.core.mail import EmailMessage
        from notifications.brevo import BrevoEmailBackend
        calls = []

        class FakeResponse:
            status = 201
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def fake_urlopen(request, timeout=0):
            calls.append((request.full_url, request.get_header("Api-key"), json.loads(request.data)))
            return FakeResponse()

        import json
        with self.settings(BREVO_API_KEY="key-for-test", DEFAULT_FROM_EMAIL="CLPTrack <from@example.com>"):
            with mock.patch("urllib.request.urlopen", fake_urlopen):
                n = BrevoEmailBackend().send_messages([EmailMessage("Hello", "Body", "CLPTrack <from@example.com>", ["to@example.com"])])
        self.assertEqual(n, 1)
        url, key, payload = calls[0]
        self.assertIn("api.brevo.com", url)
        self.assertEqual(key, "key-for-test")
        self.assertEqual(payload["sender"], {"email": "from@example.com", "name": "CLPTrack"})
        self.assertEqual(payload["to"], [{"email": "to@example.com"}])
        self.assertEqual(payload["subject"], "Hello")


class OneBadAddressTests(TestCase):
    """An email the mail service refuses must not stop everybody else's."""

    def test_the_other_students_still_get_their_reminder(self):
        from datetime import timedelta
        from unittest import mock
        from django.core import mail
        from django.utils import timezone
        from accounts.models import User
        from notifications import emails
        from notifications.models import NotificationLog
        from progress.models import Deliverable
        now = timezone.now()
        Deliverable.objects.create(title="Reflection 2", order=1, due_at=now + timedelta(days=3, hours=1))
        for name in ("first", "broken", "last"):
            User.objects.create_user(name, role="student", password="x", email=f"{name}@example.com")
        real_send = emails.send_mail

        def refuse_one(subject, body, sender, to):
            if to == ["broken@example.com"]:
                raise OSError("the mail service refused this address")
            return real_send(subject, body, sender, to)

        with mock.patch.object(emails, "send_mail", side_effect=refuse_one):
            sent = emails.send_deadline_reminders(now)
        self.assertEqual(sent, 2)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["first@example.com", "last@example.com"])
        self.assertFalse(NotificationLog.objects.filter(recipient__username="broken").exists())   # so it is tried again tomorrow


class ReminderWindowTests(TestCase):
    def test_a_reminder_still_goes_out_if_the_job_missed_a_day(self):
        from datetime import timedelta
        from django.core import mail
        from django.utils import timezone
        from accounts.models import User
        from notifications import emails
        from progress.models import Deliverable
        import datetime
        now = datetime.datetime(2026, 11, 10, 6, 0, tzinfo=timezone.get_current_timezone())   # the 06:00 run
        Deliverable.objects.create(title="Reflection 3", order=1, due_at=now + timedelta(days=2, hours=5))   # 12 Nov 11:00
        User.objects.create_user("stu", role="student", password="x", email="stu@example.com")
        self.assertEqual(emails.send_deadline_reminders(now), 1)      # the three day reminder, a day late
        self.assertIn("is due in 2 days", mail.outbox[0].subject)
        self.assertEqual(emails.send_deadline_reminders(now), 0)      # and never twice
        self.assertEqual(emails.send_deadline_reminders(now + timedelta(days=1, hours=6)), 1)   # then the one day reminder
        self.assertIn("is due in 1 day", mail.outbox[1].subject)   # 11 Nov 12:00, due tomorrow morning


class TwoRunsAtOnceTests(TestCase):
    """The same email must not go out twice, even if two daily runs overlap."""

    def setUp(self):
        self.student = User.objects.create_user("stu", role="student", password="x", email="stu@example.com")

    def test_the_database_refuses_a_second_row_for_the_same_email(self):
        from django.db import IntegrityError, transaction
        NotificationLog.objects.create(kind="reminder", recipient=self.student, subject="a", reference="r1")
        with self.assertRaises(IntegrityError), transaction.atomic():
            NotificationLog.objects.create(kind="reminder", recipient=self.student, subject="a", reference="r1")

    def test_a_second_run_during_sending_sends_nothing(self):
        from unittest import mock
        real_send = emails.send_mail
        inner = []

        def second_run_starts_meanwhile(subject, body, sender, to):
            # while the first run is sending, a second run tries the same email
            inner.append(emails._send("reminder", self.student, subject, body, "same-ref"))
            return real_send(subject, body, sender, to)

        with mock.patch.object(emails, "send_mail", side_effect=second_run_starts_meanwhile):
            first = emails._send("reminder", self.student, "Due soon", "text", "same-ref")
        self.assertTrue(first)
        self.assertEqual(inner, [False])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(NotificationLog.objects.filter(reference="same-ref").count(), 1)

    def test_a_refused_email_is_tried_again_next_time(self):
        from unittest import mock
        with mock.patch.object(emails, "send_mail", side_effect=OSError("refused")):
            self.assertFalse(emails._send("reminder", self.student, "Due soon", "text", "ref-2"))
        self.assertFalse(NotificationLog.objects.filter(reference="ref-2").exists())
        self.assertTrue(emails._send("reminder", self.student, "Due soon", "text", "ref-2"))
        self.assertEqual(len(mail.outbox), 1)


from django.db import connection
from django.test import TransactionTestCase
import unittest


@unittest.skipUnless(connection.vendor == "postgresql", "needs a database that two connections can share")
class TwoThreadsAtOnceTests(TransactionTestCase):
    """Two real database connections send the same email at the same instant: only one gets through."""

    def test_only_one_of_two_simultaneous_sends_goes_out(self):
        import threading
        from django.db import connections
        student = User.objects.create_user("stu", role="student", password="x", email="stu@example.com")
        start = threading.Barrier(2)
        results = []

        def run():
            try:
                start.wait()
                results.append(emails._send("reminder", student, "Due soon", "text", "race-ref"))
            finally:
                connections.close_all()

        threads = [threading.Thread(target=run) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(NotificationLog.objects.filter(reference="race-ref").count(), 1)

"""Tests for the pages. Mostly checking who is allowed to see what."""
from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class PageAccessTests(TestCase):
    def setUp(self):
        self.supervisor = User.objects.create_user("sup", role="supervisor", password="x")
        self.student = User.objects.create_user("stu", role="student", password="x", supervisor=self.supervisor,
                                                first_name="Zahra", last_name="Mahmood")
        self.other_supervisor = User.objects.create_user("sup2", role="supervisor", password="x")

    def test_anonymous_user_is_sent_to_sign_in(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_student_lands_on_the_timeline(self):
        self.client.login(username="stu", password="x")
        response = self.client.get(reverse("home"), follow=True)
        self.assertContains(response, "My CLP timeline")

    def test_student_cannot_open_the_supervisor_page(self):
        self.client.login(username="stu", password="x")
        response = self.client.get(reverse("supervisor_home"))
        self.assertEqual(response.status_code, 403)

    def test_supervisor_sees_only_their_own_students(self):
        self.client.login(username="sup2", password="x")
        response = self.client.get(reverse("supervisor_home"))
        self.assertNotContains(response, "Zahra Mahmood")
        self.client.login(username="sup", password="x")
        response = self.client.get(reverse("supervisor_home"))
        self.assertContains(response, "Zahra Mahmood")


class CoordinatorTests(TestCase):
    def test_coordinator_sees_every_supervisor_and_student_cannot(self):
        User.objects.create_user("coord", role="coordinator", password="x")
        sup = User.objects.create_user("supa", role="supervisor", password="x", first_name="Adeeb", last_name="Sulaiman")
        User.objects.create_user("stu9", role="student", password="x", supervisor=sup, first_name="Mona", last_name="Khalil")
        self.client.login(username="coord", password="x")
        response = self.client.get(reverse("coordinator_home"))
        self.assertContains(response, "Adeeb Sulaiman")
        self.assertContains(response, "Mona Khalil")
        self.client.login(username="stu9", password="x")
        self.assertEqual(self.client.get(reverse("coordinator_home")).status_code, 403)

    def test_student_without_a_supervisor_is_still_listed(self):
        User.objects.create_user("coord", role="coordinator", password="x")
        User.objects.create_user("lost", role="student", password="x", first_name="Hind", last_name="Jaber")
        self.client.login(username="coord", password="x")
        response = self.client.get(reverse("coordinator_home"))
        self.assertContains(response, "No supervisor yet")
        self.assertContains(response, "Hind Jaber")


class CohortStatisticsTests(TestCase):
    """The numbers on the coordinator page, checked against records we create here."""

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from progress.models import Deliverable, Meeting, Submission
        from risk.models import RiskScore
        self.now = timezone.now()
        User.objects.create_user("coord", role="coordinator", password="x")
        sup = User.objects.create_user("supa", role="supervisor", password="x", first_name="Adeeb", last_name="Sulaiman")
        self.good = User.objects.create_user("good", role="student", password="x", supervisor=sup, first_name="Mona", last_name="Khalil")
        self.behind = User.objects.create_user("behind", role="student", password="x", supervisor=sup, first_name="Faris", last_name="Nasser")
        self.past = Deliverable.objects.create(title="Reflection 1", order=1, due_at=self.now - timedelta(days=5))
        self.future = Deliverable.objects.create(title="Reflection 2", order=2, due_at=self.now + timedelta(days=9))
        # Mona handed in one day late and met her supervisor this week, Faris did neither
        Submission.objects.create(student=self.good, deliverable=self.past, filename="r1.pdf",
                                  submitted_at=self.now - timedelta(days=3, hours=12))
        Meeting.objects.create(student=self.good, held_on=timezone.localdate(self.now) - timedelta(days=2), discussed="x")
        today = timezone.localdate(self.now)   # the date in Bahrain, the one the site uses
        RiskScore.objects.create(student=self.good, scored_on=today, score=6, status="green",
                                 breakdown={"overdue": {"value": 0, "weight": 35, "points": 0.0},
                                            "lateness": {"value": 0.14, "weight": 20, "points": 2.9}})
        RiskScore.objects.create(student=self.behind, scored_on=today, score=62, status="red",
                                 breakdown={"overdue": {"value": 1, "weight": 35, "points": 35.0},
                                            "supervision": {"value": 1, "weight": 25, "points": 25.0}})
        RiskScore.objects.create(student=self.behind, scored_on=today - timedelta(days=1), score=40, status="amber", breakdown={})
        self.client.login(username="coord", password="x")
        self.response = self.client.get(reverse("coordinator_home"))

    def test_deliverable_counts_handed_in_late_and_missing(self):
        rows = {r["deliverable"].title: r for r in self.response.context["deliverables"]}
        past = rows["Reflection 1"]
        self.assertEqual((past["submitted"], past["late"], past["missing"], past["percent"]), (1, 1, 1, 50))
        future = rows["Reflection 2"]
        self.assertFalse(future["due"])
        self.assertEqual(future["missing"], 0)  # not due yet, so nobody is missing it

    def test_attention_list_is_worst_first_with_the_main_reason(self):
        attention = self.response.context["attention"]
        self.assertEqual([a["user"].username for a in attention], ["behind"])
        self.assertEqual(attention[0]["reason"], "work overdue")
        self.assertContains(self.response, "Main reason: work overdue")

    def test_meeting_groups_and_supervisor_line(self):
        self.assertEqual(self.response.context["meetings"], {"week": 1, "fortnight": 0, "older": 0, "never": 1})
        group = self.response.context["groups"][0]
        self.assertEqual((group["average"], group["missing"], group["no_meeting"]), (34, 1, 1))
        self.assertEqual(self.response.context["totals"]["missing"], 1)

    def test_meetings_waiting_for_confirmation_are_counted(self):
        self.assertEqual(self.response.context["totals"]["waiting"], 1)
        self.assertEqual(self.response.context["groups"][0]["waiting"], 1)
        self.assertContains(self.response, "Meetings waiting for confirmation")

    def test_colour_history_counts_each_day(self):
        history = self.response.context["history"]
        self.assertEqual(len(history["labels"]), 2)
        self.assertEqual((history["green"], history["amber"], history["red"]), ([0, 1], [1, 0], [0, 1]))


class ExportTests(TestCase):
    def setUp(self):
        self.supervisor = User.objects.create_user("sup", role="supervisor", password="x")
        self.other = User.objects.create_user("sup2", role="supervisor", password="x")
        User.objects.create_user("stu", role="student", password="x", supervisor=self.supervisor,
                                 first_name="Zahra", last_name="Mahmood", student_id="202300001")
        User.objects.create_user("stu2", role="student", password="x", supervisor=self.other,
                                 first_name="Omar", last_name="Khalid", student_id="202300002")

    def test_supervisor_downloads_only_their_own_students(self):
        self.client.login(username="sup", password="x")
        response = self.client.get(reverse("export_csv"))
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn("attachment", response["Content-Disposition"])
        text = response.content.decode()
        self.assertIn("202300001,Zahra Mahmood", text)
        self.assertNotIn("Omar Khalid", text)
        self.assertIn("not scored", text)

    def test_coordinator_downloads_everyone(self):
        User.objects.create_user("coord", role="coordinator", password="x")
        self.client.login(username="coord", password="x")
        text = self.client.get(reverse("export_csv")).content.decode()
        self.assertIn("Zahra Mahmood", text)
        self.assertIn("Omar Khalid", text)

    def test_student_cannot_download(self):
        self.client.login(username="stu", password="x")
        self.assertEqual(self.client.get(reverse("export_csv")).status_code, 403)


class EarlyUploadTests(TestCase):
    def test_early_upload_is_not_counted_against_due_work(self):
        from datetime import timedelta
        from django.utils import timezone
        from progress.models import Deliverable, Submission
        from dashboard.views import summary_for
        sup = User.objects.create_user("sup", role="supervisor", password="x")
        stu = User.objects.create_user("stu", role="student", password="x", supervisor=sup)
        now = timezone.now()
        due = Deliverable.objects.create(title="Past", order=1, due_at=now - timedelta(days=2))
        later = Deliverable.objects.create(title="Future", order=2, due_at=now + timedelta(days=5))
        Submission.objects.create(student=stu, deliverable=due, filename="a.pdf", data=b"x", submitted_at=now - timedelta(days=3))
        Submission.objects.create(student=stu, deliverable=later, filename="b.pdf", data=b"x", submitted_at=now)
        row = summary_for(stu, now)
        self.assertEqual(row["submitted"], 1)
        self.assertEqual(row["early"], 1)
        self.assertEqual(row["missing"], 0)


class NextStepsTests(TestCase):
    def test_student_gets_plain_advice_from_their_records(self):
        from datetime import timedelta
        from django.utils import timezone
        from progress.models import Deliverable, Meeting, Action
        from dashboard.views import next_steps, timeline_for
        sup = User.objects.create_user("sup", role="supervisor", password="x")
        stu = User.objects.create_user("stu", role="student", password="x", supervisor=sup)
        now = timezone.now()
        Deliverable.objects.create(title="Reflection 1", order=1, due_at=now - timedelta(days=3))
        Deliverable.objects.create(title="Proposal", order=2, due_at=now + timedelta(days=4))
        m = Meeting.objects.create(student=stu, held_on=timezone.localdate(now - timedelta(days=12)), discussed="x")
        Action.objects.create(meeting=m, description="do it")
        steps = [s["text"] for s in next_steps(stu, timeline_for(stu, now), now)]
        self.assertIn("Upload Reflection 1, it is 3 days overdue", steps)
        self.assertTrue(any("12 days ago" in t for t in steps))
        self.assertTrue(any("1 agreed action is still open" in t for t in steps))
        self.assertTrue(any("Proposal is due in" in t for t in steps))
        self.assertEqual(steps[0], "Upload Reflection 1, it is 3 days overdue")


    def test_work_due_late_yesterday_is_one_day_overdue_this_morning(self):
        from datetime import datetime, timedelta
        from django.utils import timezone
        from progress.models import Deliverable
        from dashboard.views import next_steps, timeline_for
        sup = User.objects.create_user("sup", role="supervisor", password="x")
        stu = User.objects.create_user("stu", role="student", password="x", supervisor=sup)
        tz = timezone.get_current_timezone()
        now = timezone.make_aware(datetime(2026, 12, 8, 9, 0), tz)
        Deliverable.objects.create(title="Thesis", order=1, due_at=timezone.make_aware(datetime(2026, 12, 7, 23, 55), tz))
        steps = [s["text"] for s in next_steps(stu, timeline_for(stu, now), now)]
        self.assertIn("Upload Thesis, it is 1 day overdue", steps)


class ProgressBarTests(TestCase):
    def test_the_milestone_bar_counts_what_is_handed_in(self):
        from datetime import timedelta
        from django.utils import timezone
        from progress.models import Deliverable, Submission
        from dashboard.views import progress_for, timeline_for
        now = timezone.now()
        student = User.objects.create_user("stu", role="student", password="x")
        first = Deliverable.objects.create(title="Reflection 1", order=1, due_at=now - timedelta(days=6))
        Deliverable.objects.create(title="Proposal", order=2, due_at=now - timedelta(days=1))
        Deliverable.objects.create(title="Reflection 2", order=3, due_at=now + timedelta(days=3))
        Deliverable.objects.create(title="Thesis", order=4, due_at=now + timedelta(days=60))
        Submission.objects.create(student=student, deliverable=first, filename="r1.pdf", submitted_at=now - timedelta(days=7))
        self.assertEqual(progress_for(timeline_for(student, now)), {"done": 1, "total": 4, "percent": 25, "before": 0})
        self.client.login(username="stu", password="x")
        page = self.client.get(reverse("student_home"))
        self.assertContains(page, "1 of 4 handed in, 25%")
        for state in ("ms-done", "ms-missing", "ms-soon", "ms-upcoming"):   # one block of each kind
            self.assertContains(page, f'class="ms {state}" title=')


class StuckInRedTests(TestCase):
    """A student red for two weeks in a row is listed first on the coordinator page."""

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from risk.models import RiskScore
        today = timezone.localdate()
        User.objects.create_user("coord", role="coordinator", password="x")
        sup = User.objects.create_user("supa", role="supervisor", password="x")
        self.stuck = User.objects.create_user("stuck", role="student", password="x", supervisor=sup)
        self.fresh = User.objects.create_user("fresh", role="student", password="x", supervisor=sup)
        # stuck: amber long ago, then red every day for the last 15 days, a lower score than fresh
        RiskScore.objects.create(student=self.stuck, scored_on=today - timedelta(days=20), score=40, status="amber", breakdown={})
        for day in range(15):
            RiskScore.objects.create(student=self.stuck, scored_on=today - timedelta(days=day), score=61, status="red", breakdown={})
        # fresh: red only since yesterday, with a higher score
        RiskScore.objects.create(student=self.fresh, scored_on=today - timedelta(days=2), score=50, status="amber", breakdown={})
        RiskScore.objects.create(student=self.fresh, scored_on=today - timedelta(days=1), score=80, status="red", breakdown={})
        RiskScore.objects.create(student=self.fresh, scored_on=today, score=80, status="red", breakdown={})
        self.client.login(username="coord", password="x")
        self.response = self.client.get(reverse("coordinator_home"))

    def test_counts_the_unbroken_run_of_red_days(self):
        from django.utils import timezone
        from dashboard.views import red_days
        today = timezone.localdate()
        self.assertEqual(red_days(self.stuck, today), 15)
        self.assertEqual(red_days(self.fresh, today), 2)

    def test_stuck_student_comes_first_with_a_note(self):
        attention = self.response.context["attention"]
        self.assertEqual([a["user"].username for a in attention], ["stuck", "fresh"])
        self.assertEqual(self.response.context["totals"]["stuck"], 1)
        self.assertContains(self.response, "Red for 15 days, follow up with the supervisor")
        self.assertContains(self.response, "1 red for two weeks or more")


class ErrorPageTests(TestCase):
    def test_a_blocked_page_explains_itself(self):
        User.objects.create_user("stu", role="student", password="x")
        self.client.login(username="stu", password="x")
        response = self.client.get(reverse("coordinator_home"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "You cannot open this page", status_code=403)


class CohortPageQueryTests(TestCase):
    """The coordinator page asks the database the same number of questions however many students there are."""

    def make_cohort(self, start, size):
        from datetime import timedelta
        from django.utils import timezone
        from progress.models import Action, Deliverable, Meeting, Submission
        from risk.models import RiskScore
        now, today = timezone.now(), timezone.localdate()
        sups = list(User.objects.filter(role="supervisor"))
        deliverables = list(Deliverable.objects.order_by("order"))
        for n in range(start, start + size):
            student = User.objects.create_user(f"s{n}", role="student", password="x", supervisor=sups[n % len(sups)],
                                               first_name="Student", last_name=str(n))
            Submission.objects.create(student=student, deliverable=deliverables[0], filename="a.pdf",
                                      submitted_at=now - timedelta(days=9))
            meeting = Meeting.objects.create(student=student, held_on=today - timedelta(days=n % 20), discussed="x")
            Action.objects.create(meeting=meeting, description="do it")
            for day in range(3):
                status = ("green", "amber", "red")[n % 3]
                RiskScore.objects.create(student=student, scored_on=today - timedelta(days=day * 7), score=20 + 20 * (n % 3),
                                         status=status, breakdown={"overdue": {"value": 1, "weight": 35, "points": 35.0}})

    def count_queries(self, url):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(url).status_code, 200)
        return len(queries)

    def counts(self):
        """Queries for the cohort page, the export and one supervisor's page."""
        result = [self.count_queries(reverse("coordinator_home")), self.count_queries(reverse("export_csv"))]
        self.client.login(username="supa", password="x")
        result.append(self.count_queries(reverse("supervisor_home")))
        self.client.login(username="coord", password="x")
        return result

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from progress.models import Deliverable
        now = timezone.now()
        User.objects.create_user("coord", role="coordinator", password="x")
        for name in ("supa", "supb"):
            User.objects.create_user(name, role="supervisor", password="x")
        for order, days in enumerate((-20, -10, -2, 5, 15, 30), start=1):
            Deliverable.objects.create(title=f"Item {order}", order=order, due_at=now + timedelta(days=days))
        self.client.login(username="coord", password="x")

    def test_query_count_does_not_grow_with_the_cohort(self):
        self.make_cohort(0, 10)
        ten = self.counts()
        self.make_cohort(10, 10)
        self.assertEqual(self.counts(), ten)
        self.assertLess(ten[0], 20)   # it was 91 for ten students before the records were loaded together


class DryRunFixesTests(TestCase):
    """The six changes made after walking through the usability session tasks on a copy of the site."""

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from progress.models import Action, Deliverable, Meeting
        from risk.models import RiskScore
        today = timezone.localdate()
        self.sup = User.objects.create_user("supa", role="supervisor", password="x")
        self.stu = User.objects.create_user("stu", role="student", password="x", supervisor=self.sup,
                                            first_name="Mona", last_name="Khalil")
        self.deliverable = Deliverable.objects.create(title="Reflection 5", order=1, due_at=timezone.now() + timedelta(days=3))
        meeting = Meeting.objects.create(student=self.stu, held_on=today - timedelta(days=1), discussed="Plan")
        Action.objects.create(meeting=meeting, description="Book the sessions")
        # actions adds the most points but is listed last in the stored order
        RiskScore.objects.create(student=self.stu, scored_on=today, score=9, status="green", breakdown={
            "overdue": {"value": 0, "weight": 35, "points": 0.0},
            "supervision": {"value": 0, "weight": 25, "points": 0.0},
            "proximity": {"value": 0.4, "weight": 10, "points": 4.0},
            "actions": {"value": 0.5, "weight": 10, "points": 5.0}})

    def test_score_table_uses_plain_names_with_the_biggest_reason_first(self):
        self.client.login(username="stu", password="x")
        page = self.client.get(reverse("student_home")).content.decode()
        table = page[page.index("Why this score"):]
        self.assertNotIn(">Supervision<", table)
        self.assertNotIn(">Proximity<", table)
        self.assertLess(table.index("Open actions"), table.index("Deadline close"))
        self.assertLess(table.index("Deadline close"), table.index("Work overdue"))

    def test_one_open_action_is_it_and_the_button_says_mark_done(self):
        self.client.login(username="stu", password="x")
        self.assertContains(self.client.get(reverse("student_home")), "1 agreed action is still open, tick it off when done")
        self.assertContains(self.client.get(reverse("meetings")), ">Mark done</button>")

    def test_upload_page_names_the_allowed_files(self):
        self.client.login(username="stu", password="x")
        page = self.client.get(reverse("submit", args=[self.deliverable.id]))
        self.assertContains(page, "PDF, Word, PowerPoint, zip or image, up to 20 MB.")

    def test_first_password_box_says_which_password(self):
        self.stu.must_change_password = True
        self.stu.save()
        self.client.login(username="stu", password="x")
        self.assertContains(self.client.get(reverse("password_change")), "First password, the one you were given")
        self.stu.must_change_password = False
        self.stu.save()
        self.assertContains(self.client.get(reverse("password_change")), "Current password")

    def test_supervisor_sees_which_meetings_wait_for_confirmation(self):
        self.client.login(username="supa", password="x")
        page = self.client.get(reverse("supervisor_home"))
        self.assertContains(page, "Meetings waiting for your confirmation")
        self.assertContains(page, f'href="/students/{self.stu.id}/#meetings"')
        self.assertContains(page, '<a href="#to-confirm">Meetings to confirm</a>')


class SecondDryRunFixesTests(TestCase):
    """The changes made after the second walk through the session tasks, on 28 November."""

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from progress.models import Action, Deliverable, Meeting
        from risk.models import RiskScore
        today = timezone.localdate()
        self.sup = User.objects.create_user("supb", role="supervisor", password="x")
        self.low = User.objects.create_user("aaa", role="student", password="x", supervisor=self.sup, first_name="Adam", last_name="Able")
        self.high = User.objects.create_user("zzz", role="student", password="x", supervisor=self.sup, first_name="Zara", last_name="Zane")
        RiskScore.objects.create(student=self.low, scored_on=today, score=5, status="green", breakdown={})
        RiskScore.objects.create(student=self.high, scored_on=today, score=9, status="green", breakdown={})
        self.deliverable = Deliverable.objects.create(title="Due tonight", order=1, due_at=timezone.now() + timedelta(hours=3))
        meeting = Meeting.objects.create(student=self.low, held_on=today - timedelta(days=1), discussed="Plan")
        self.action = Action.objects.create(meeting=meeting, description="Book the sessions")

    def test_supervisor_list_puts_the_highest_score_first(self):
        self.client.login(username="supb", password="x")
        page = self.client.get(reverse("supervisor_home")).content.decode()
        table = page[page.index("<tbody"):]
        self.assertLess(table.index("Zara"), table.index("Adam"))

    def test_deadline_on_the_same_day_says_today(self):
        # pinned to midday with the deadline at eight in the evening, so the test passes at any hour
        from unittest import mock
        from django.utils import timezone
        noon = timezone.localtime().replace(hour=12, minute=0, second=0, microsecond=0)
        self.deliverable.due_at = noon.replace(hour=20)
        self.deliverable.save()
        self.client.login(username="aaa", password="x")
        with mock.patch("django.utils.timezone.now", return_value=noon):
            page = self.client.get(reverse("student_home")).content.decode()
        self.assertIn(">Today</div><div class=\"label\">Days to next deadline", page)

    def test_mark_done_says_so(self):
        self.client.login(username="aaa", password="x")
        response = self.client.post(reverse("mark_done", args=[self.action.id]), follow=True)
        self.assertContains(response, "Marked done: Book the sessions")

    def test_preview_now_column_matches_the_stored_score(self):
        from risk.models import RiskScore
        from risk.views import what_if
        data = {"overdue": 25, "lateness": 20, "supervision": 35, "proximity": 10, "actions": 10, "amber_from": 30, "red_from": 60}
        rows = what_if(data)["rows"]
        for row in rows:
            self.assertEqual(row["now"]["score"], RiskScore.objects.filter(student=row["user"]).first().score)


class SupervisorCoordinatorRetestFixesTests(TestCase):
    """The changes made after the walk through the supervisor and coordinator tasks on 21 December."""

    def setUp(self):
        from django.utils import timezone
        from progress.models import Meeting
        from risk.models import RiskScore
        self.sup = User.objects.create_user("supr", role="supervisor", password="x")
        User.objects.create_user("coordr", role="coordinator", password="x")
        scored = User.objects.create_user("scored", role="student", password="x", supervisor=self.sup)
        self.new = User.objects.create_user("newone", role="student", password="x", supervisor=self.sup)
        RiskScore.objects.create(student=scored, scored_on=timezone.localdate(), score=10, status="green", breakdown={})
        self.meeting = Meeting.objects.create(student=scored, held_on=timezone.localdate(), discussed="Plan for chapter 3")

    def test_cohort_counts_students_not_scored_yet(self):
        # two students, one green and one added since the daily run: the tiles must add up to the total
        self.client.login(username="coordr", password="x")
        page = self.client.get(reverse("coordinator_home"))
        self.assertContains(page, "Not scored yet")
        self.assertEqual(page.context["totals"]["none"], 1)
        totals = page.context["totals"]
        self.assertEqual(totals["green"] + totals["amber"] + totals["red"] + totals["none"], totals["students"])

    def test_supervisor_page_counts_students_not_scored_yet(self):
        self.client.login(username="supr", password="x")
        self.assertContains(self.client.get(reverse("supervisor_home")), "Not scored yet")

    def test_no_not_scored_tile_when_everyone_is_scored(self):
        self.new.delete()
        self.client.login(username="coordr", password="x")
        self.assertNotContains(self.client.get(reverse("coordinator_home")), "Not scored yet")

    def test_supervisor_confirms_a_meeting_from_the_dashboard_and_stays_there(self):
        self.client.login(username="supr", password="x")
        page = self.client.get(reverse("supervisor_home"))
        self.assertContains(page, f'action="{reverse("review_meeting", args=[self.meeting.id])}"')
        self.assertContains(page, "Plan for chapter 3")
        response = self.client.post(reverse("review_meeting", args=[self.meeting.id]),
                                    {"decision": "confirmed", "back": "dashboard"})
        self.assertRedirects(response, reverse("supervisor_home"))
        self.meeting.refresh_from_db()
        self.assertEqual(self.meeting.status, "confirmed")
        self.assertNotContains(self.client.get(reverse("supervisor_home")), "Meetings waiting for your confirmation")

    def test_confirming_from_the_student_page_still_returns_there(self):
        self.client.login(username="supr", password="x")
        response = self.client.post(reverse("review_meeting", args=[self.meeting.id]), {"decision": "confirmed"})
        self.assertRedirects(response, reverse("student_detail", args=[self.meeting.student_id]))

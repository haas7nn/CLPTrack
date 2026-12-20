"""The risk score, which is the heart of the whole system.

We look at five signs of how a student is doing. Each sign becomes a number
from 0 (all fine) to 1 (as bad as it gets), we multiply it by its weight, and
add the five up to get a score out of 100.

    below 30   green
    30 to 59   amber
    60 and up  red

The coordinator changes the weights and the cut off points on the score settings
page. Until they do, the starting values written below are used.
"""
from datetime import date

from django.conf import settings
from django.utils import timezone

from progress.models import Action, Deliverable, Submission, Meeting, late_days

DEFAULT_WEIGHTS = {
    "overdue": 35,      # share of due deliverables with no submission
    "lateness": 20,     # average delay of submitted work, capped at 7 days
    "supervision": 25,  # days since the last meeting beyond the weekly rule, capped at 14
    "proximity": 10,    # a deadline within 7 days with nothing uploaded
    "actions": 10,      # share of agreed actions still open
}
# the names people see, the same on the student page, the supervisor page, the settings page and in emails
INDICATOR_LABELS = {
    "overdue": "Work overdue",
    "lateness": "Work handed in late",
    "supervision": "No recent meeting",
    "proximity": "Deadline close",
    "actions": "Open actions",
}
LATENESS_CAP_DAYS = 7
MEETING_RULE_DAYS = 7
SUPERVISION_CAP_DAYS = 14
PROXIMITY_WINDOW_DAYS = 7


def saved_settings():
    """The row the coordinator saved on the score settings page, or None if they never did."""
    from .models import ScoreSettings
    return ScoreSettings.objects.first()


def weights():
    """The five weights in use: the coordinator's saved ones, or the starting values above."""
    saved = saved_settings()
    if saved:
        return saved.weights()
    return getattr(settings, "RISK_WEIGHTS", DEFAULT_WEIGHTS)


def thresholds():
    """The two cut off points in use, amber from and red from."""
    saved = saved_settings()
    if saved:
        return saved.amber_from, saved.red_from
    return getattr(settings, "RISK_AMBER_FROM", 30), getattr(settings, "RISK_RED_FROM", 60)


def semester_start():
    """The first day of the semester, where the meeting gap starts counting for a student with no meeting."""
    return getattr(settings, "SEMESTER_START", date(2026, 9, 13))


def clamp(value):
    """Makes sure a number stays between 0 and 1."""
    return max(0.0, min(1.0, value))


def overdue_indicator(student, now):
    """Of the things already due, what share has nothing handed in."""
    due = [d for d in Deliverable.objects.filter(due_at__lt=now) if student.counts(d)]
    total = len(due)
    if total == 0:
        return 0.0
    submitted = Submission.objects.filter(student=student, deliverable__in=due).values("deliverable").distinct().count()
    return clamp((total - submitted) / total)


def lateness_indicator(student):
    """On average, how many days late is this student, out of the 7 day cap."""
    submissions = list(Submission.objects.filter(student=student).defer("data").select_related("deliverable"))
    if not submissions:
        return 0.0
    average = sum(s.days_late() for s in submissions) / len(submissions)
    return clamp(average / LATENESS_CAP_DAYS)


def supervision_indicator(student, today):
    """How long since the last meeting, beyond the one week that is allowed."""
    # a meeting the supervisor marked as not held does not count
    last = Meeting.counted().filter(student=student).order_by("-held_on").first()
    # with no meeting, count from the semester start, or from the day a late added student was added
    start = max(semester_start(), student.tracked_from) if student.tracked_from else semester_start()
    since = last.held_on if last else start
    gap = (today - since).days
    return clamp((gap - MEETING_RULE_DAYS) / SUPERVISION_CAP_DAYS)


def proximity_indicator(student, now):
    """Is the next deadline close, with nothing uploaded for it yet."""
    # the nearest deadline this student has not handed anything in for
    upcoming = (Deliverable.objects.filter(due_at__gte=now).exclude(submissions__student=student)
                .order_by("due_at").first())
    if upcoming is None:
        return 0.0
    days_left = (upcoming.due_at - now).total_seconds() / 86400  # fractional days, so a deadline in 2.5 days counts as 2.5
    if days_left >= PROXIMITY_WINDOW_DAYS:
        return 0.0
    return clamp((PROXIMITY_WINDOW_DAYS - days_left) / PROXIMITY_WINDOW_DAYS)


def actions_indicator(student):
    """What share of the things agreed in meetings are still not done."""
    actions = Action.objects.filter(meeting__student=student).exclude(meeting__status=Meeting.Status.REJECTED)
    total = actions.count()
    if total == 0:
        return 0.0
    return clamp(actions.filter(done=False).count() / total)


def status_for(score, cutoffs=None):
    """Turns a score into a colour using the cut off points."""
    amber_from, red_from = cutoffs or thresholds()
    if score >= red_from:
        return "red"
    if score >= amber_from:
        return "amber"
    return "green"


def result_from(values, use_weights, cutoffs=None):
    """Turns the five values into points, a score and a colour."""
    breakdown = {name: {"value": round(value, 2), "weight": use_weights[name], "points": round(value * use_weights[name], 1)}
                 for name, value in values.items()}
    score = round(sum(part["points"] for part in breakdown.values()))
    return {"score": score, "status": status_for(score, cutoffs), "breakdown": breakdown}


def compute(student, now=None, use_weights=None, cutoffs=None):
    """Works out the score for one student and says what each sign contributed.

    use_weights and cutoffs are only given by the what if preview, to try values without saving them.
    """
    now = now or timezone.now()
    today = timezone.localdate(now)   # the date in Bahrain, not in UTC
    values = {
        "overdue": overdue_indicator(student, now),
        "lateness": lateness_indicator(student),
        "supervision": supervision_indicator(student, today),
        "proximity": proximity_indicator(student, now),
        "actions": actions_indicator(student),
    }
    return result_from(values, use_weights or weights(), cutoffs)


def values_for_many(students, now):
    """The five values for many students at once, from four database queries in all.

    The same rules as the five functions above, worked out in memory. Asking the database once per
    student per sign took about 200 queries for ten students, which on the live database was slow
    enough for the score settings page to fail.
    """
    from collections import defaultdict
    from django.db.models import Max

    today = timezone.localdate(now)
    ids = [s.id for s in students]
    deliverables = list(Deliverable.objects.all())
    handed_in = defaultdict(set)    # student id: deliverable ids with a submission
    delays = defaultdict(list)      # student id: days late of each submission
    due_at = {d.id: d.due_at for d in deliverables}
    for sid, did, submitted_at in Submission.objects.filter(student_id__in=ids).values_list(
            "student_id", "deliverable_id", "submitted_at"):
        handed_in[sid].add(did)
        delays[sid].append(late_days(submitted_at - due_at[did]))
    last_meeting = dict(Meeting.counted().filter(student_id__in=ids).values("student_id")
                        .annotate(last=Max("held_on")).values_list("student_id", "last"))
    actions = defaultdict(lambda: [0, 0])   # student id: [all, still open]
    for sid, done in (Action.objects.filter(meeting__student_id__in=ids)
                      .exclude(meeting__status=Meeting.Status.REJECTED).values_list("meeting__student_id", "done")):
        actions[sid][0] += 1
        actions[sid][1] += 0 if done else 1

    values = {}
    for student in students:
        due = [d for d in deliverables if d.due_at < now and student.counts(d)]
        overdue = clamp((len(due) - sum(1 for d in due if d.id in handed_in[student.id])) / len(due)) if due else 0.0
        mine = delays[student.id]
        lateness = clamp(sum(mine) / len(mine) / LATENESS_CAP_DAYS) if mine else 0.0
        start = max(semester_start(), student.tracked_from) if student.tracked_from else semester_start()
        gap = (today - last_meeting.get(student.id, start)).days
        supervision = clamp((gap - MEETING_RULE_DAYS) / SUPERVISION_CAP_DAYS)
        upcoming = [d for d in deliverables if d.due_at >= now and d.id not in handed_in[student.id]]
        proximity = 0.0
        if upcoming:
            days_left = (min(d.due_at for d in upcoming) - now).total_seconds() / 86400
            if days_left < PROXIMITY_WINDOW_DAYS:
                proximity = clamp((PROXIMITY_WINDOW_DAYS - days_left) / PROXIMITY_WINDOW_DAYS)
        total, still_open = actions[student.id]
        values[student.id] = {"overdue": overdue, "lateness": lateness, "supervision": supervision,
                              "proximity": proximity, "actions": clamp(still_open / total) if total else 0.0}
    return values


def save_many(students, now=None):
    """Works out and stores today's score for many students at once, replacing earlier rows from today."""
    from django.db import transaction
    from .models import RiskScore
    now = now or timezone.now()
    today = timezone.localdate(now)
    w, cutoffs = weights(), thresholds()
    results = {sid: result_from(v, w, cutoffs) for sid, v in values_for_many(students, now).items()}
    with transaction.atomic():
        RiskScore.objects.filter(student_id__in=results, scored_on=today).delete()
        RiskScore.objects.bulk_create([
            RiskScore(student_id=sid, scored_on=today, score=r["score"], status=r["status"], breakdown=r["breakdown"])
            for sid, r in results.items()])
    return results


def save_today(student, now=None):
    """Works out one student's score and stores it as today's row, replacing an earlier one from today.

    The daily command calls this for everyone. The pages call it for one student straight after an
    upload, a meeting or a supervisor's decision, so the colour on screen never lags behind the records.
    """
    from .models import RiskScore
    now = now or timezone.now()
    result = compute(student, now)
    RiskScore.objects.update_or_create(
        student=student, scored_on=timezone.localdate(now),
        defaults={"score": result["score"], "status": result["status"], "breakdown": result["breakdown"]},
    )
    return result

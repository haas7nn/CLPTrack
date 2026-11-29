# Walkthrough 16: fixes from a dry run of the usability session

Written 25 November 2026. Before the sessions with real participants, every one of the twelve session
tasks was carried out on a copy of the site on the laptop, with its own database, as a new participant
would: loaded from a file, first sign in, then the student, supervisor and coordinator tasks. Nothing on
the live site was touched and the copy was deleted afterwards.

## What the dry run found, and what changed

1. **The action button read like a status.** Each agreed action had a small outlined button saying
   "Done" in front of it, which looks like a label saying the action is already done. It now says
   "Mark done". File: `progress/templates/progress/meetings.html`.
2. **Two indicator names were jargon.** The "Why this score" table said Supervision and Proximity,
   while the settings page already said No recent meeting and Deadline close. There is now one set of
   names, `INDICATOR_LABELS` in `risk/scoring.py`, used by the table, the printable report, the alert
   email and a small template filter `indicator_label` in `risk/templatetags/score_labels.py`.
3. **The table was in a fixed order.** The question "which reason adds the most points" meant reading
   every row. The filter `by_points` now lists the biggest contributor first, and a line under the
   table says so.
4. **"6 Meetings to confirm" did not say which.** The supervisor had to open students one by one. The
   supervisor page now lists every meeting waiting for confirmation, oldest first, each linking to the
   meetings part of that student's page, and the tile links to the list. The names in "This week" are
   links too.
5. **"1 agreed action is still open, tick them off".** One action is now "it".
6. **The upload page did not name the allowed files** until an upload failed. It now says "PDF, Word,
   PowerPoint, zip or image, up to 20 MB" under the file box, from the same limit the form checks.
7. **"Old password" on the first sign in.** Someone who has only ever had the first password they were
   given does not think of it as old. The box now says "First password, the one you were given" on the
   first sign in and "Current password" after that.

## Changes to the session itself, not the site

The dry run also showed four tasks that could not be done as written: S2 pointed to a deliverable due
before a new participant's account, V3 asked to confirm a meeting of a student who had none, K2 used a
name that is not on the page, and the answer key for S5 said "the top row". The record sheets were
reworded. Participants are loaded under their own supervisor, so the supervisor and coordinator tasks
never show one participant the other's records.

## Questions an examiner might ask

* **Why do a dry run at all?** A fault found by a participant costs a task in the results, a fault found
  the day before costs ten minutes. It also checked the task sheet, and four tasks were wrong.
* **Does a dry run count as a usability result?** No. It is a check of the system and the script before
  testing, the results in Chapter 6 come only from the participants.

## Tests

`DryRunFixesTests` in dashboard/tests.py, five tests: plain names with the biggest reason first, "Mark
done" and "tick it off", the upload hint, the password label in both cases, and the waiting meetings
list on the supervisor page. 106 tests in all.

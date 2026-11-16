# Walkthrough 15: numbers that agree for students added late, and two safer settings

Written 17 November 2026, after reading the whole project again from the code to the host settings.

## What was wrong

A student added during the semester has a `tracked_from` date, and deadlines before it do not count
(walkthrough 13). Three places still counted every deadline for that student.

1. The spreadsheet. The column "Due so far" was one number for everybody, worked out once in
   `export_csv`. A student added last week showed 5 due in the file and 1 due on the page.
2. The cohort page. The deliverable table said "3 of 10" using the size of the whole cohort, while the
   percent beside it was worked out from the students expected to hand that deliverable in.
3. The supervisor page. The tile "Deliverables due so far" took the number from the first student in
   the list. If that student was added late, the tile was too low.

## What changed

All three now use numbers the code already had.

* `export_csv` writes `row["due_count"]`, the student's own count from `summary_for`. The separate
  count and the unused `due_count` argument of `summary_for` are gone, which is one query fewer.
* `deliverable_stats` returns `expected`, the number of students the deliverable counts for, and the
  table shows "3 of 9".
* `supervisor_home` sends `due_so_far`, the highest count among the supervisor's students, which is
  the same rule the chart on that page already used.

The student detail page also had two small gaps. A student with no name had an empty page title, and
a student with no section showed the word "section" with nothing after it. Both now fall back the way
the heading already did.

## Two safer settings

`settings.py` has a development key so the site runs on the laptop with no setup. That key is in the
repository, so anyone can read it. If the host ever lost its `SECRET_KEY` setting, the live site would
have used it without saying anything, and sessions and password reset links could then be forged. Now
the site refuses to start when `DEBUG` is 0 and `SECRET_KEY` is not set. A failed deploy on Render
leaves the previous version running, so the safe failure costs nothing.

`render.yaml` now lists `BREVO_API_KEY` and `DEFAULT_FROM_EMAIL`. Without the key the site prints
emails to its log and sends nothing, and a new deploy from the file gave no hint that they were needed.

## Known limit, said plainly

Uploaded files are stored in the database (walkthrough 6), up to 20 MB each. That is right for a free
host with no disk, and it has a ceiling: a full cohort uploading large files would fill a free database.
At the size of the programme the files belong in object storage, with only the name and size in the
database. This is future work, and the answer to "what would you do differently at scale".

## Questions an examiner might ask

* **How did you find these?** By comparing the same number on every page that shows it, for a student
  added late. The pages share `summary_for`, the three places that disagreed were the three that did
  not use it for that number.
* **Why not write a new test for each?** The existing test for late added students now checks all
  three, on the same two students, so one test tells the whole story of that rule.
* **Why does the site refuse to start instead of warning?** A warning in a log nobody reads protects
  nothing. Refusing to start is seen at once, and the old version keeps serving.

## Tests

101 tests, the same count. `test_cohort_counts_do_not_list_them_as_missing_older_work` in
`risk/tests.py` now also checks the expected count per deliverable, the "Due so far" column of the
spreadsheet for both students, and the tile on the supervisor page.

"""Changing and resetting passwords, and adding many people from a file.

Django already has these pages. We only add one thing: when a person chooses their own password,
the "must change password" mark the coordinator put on their account is removed.
"""
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse_lazy

from dashboard.views import role_required
from . import importer
from .forms import PeopleFileForm


class ChangePassword(auth_views.PasswordChangeView):
    """The change password page, also the page a new user is sent to with their first password."""
    template_name = "registration/password_change_form.html"
    success_url = reverse_lazy("home")

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # "Old password" confuses someone who has only ever had the first password they were given
        form.fields["old_password"].label = ("First password, the one you were given"
                                             if self.request.user.must_change_password else "Current password")
        return form

    def form_valid(self, form):
        # choosing the same password again would leave a first password in place
        if form.cleaned_data["new_password1"] == form.cleaned_data["old_password"]:
            form.add_error("new_password1", "Choose a password that is different from your current one.")
            return self.form_invalid(form)
        form.user.must_change_password = False
        messages.success(self.request, "Your password was changed.")
        return super().form_valid(form)


class ResetConfirm(auth_views.PasswordResetConfirmView):
    """The page reached from the forgotten password email. A password chosen here is the user's own, so the first password rule is switched off."""
    success_url = reverse_lazy("password_reset_complete")

    def form_valid(self, form):
        form.user.must_change_password = False
        return super().form_valid(form)


@role_required("coordinator")
def add_people(request):
    """The coordinator uploads a csv of students and supervisors and their accounts are created together."""
    form = PeopleFileForm(request.POST or None, request.FILES or None)
    added = problems = None
    if request.method == "POST" and form.is_valid():
        rows, problems = importer.read_rows(form.cleaned_data["file"])
        if not problems:
            new, skipped, problems = importer.check_rows(rows)
            if not problems:
                added = {"created": importer.create_accounts(new), "skipped": skipped}
                form = PeopleFileForm()
    return render(request, "accounts/add_people.html", {
        "form": form, "added": added, "problems": problems, "example": importer.EXAMPLE})


@role_required("coordinator")
def example_csv(request):
    """An example file to fill in."""
    response = HttpResponse(importer.EXAMPLE, content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="clptrack_people_example.csv"'
    return response

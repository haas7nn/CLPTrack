"""The forms people fill in: upload work, record a meeting, leave feedback."""
from django import forms
from django.utils import timezone

from .models import Feedback, Meeting

ALLOWED_TYPES = (".pdf", ".doc", ".docx", ".ppt", ".pptx", ".zip", ".png", ".jpg", ".jpeg")
MAX_SIZE_MB = 20

# every allowed kind of file starts with fixed bytes, so a renamed program cannot pass as a document
OLD_OFFICE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP = (b"PK\x03\x04", b"PK\x05\x06")
FIRST_BYTES = {
    ".pdf": (b"%PDF",),
    ".doc": (OLD_OFFICE,), ".ppt": (OLD_OFFICE,),
    ".docx": ZIP, ".pptx": ZIP, ".zip": ZIP,
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",),
}


def starts_right(f, extension):
    """True if the file's first bytes match its extension, read without losing the rest of the file."""
    f.seek(0)
    head = f.read(8)
    f.seek(0)
    return head.startswith(FIRST_BYTES[extension])


class SubmissionForm(forms.Form):
    """The upload form: one file and an optional note for the supervisor."""
    file = forms.FileField()
    note = forms.CharField(max_length=300, required=False, label="Note for your supervisor (optional)")

    def clean_file(self):
        """Only accept normal document types whose content matches their name, and nothing huge."""
        f = self.cleaned_data["file"]
        name = f.name.lower()
        if not name.endswith(ALLOWED_TYPES):
            raise forms.ValidationError("Please upload a PDF, Word, PowerPoint, zip or image file.")
        if f.size > MAX_SIZE_MB * 1024 * 1024:
            raise forms.ValidationError(f"The file is too big. The limit is {MAX_SIZE_MB} MB.")
        extension = "." + name.rsplit(".", 1)[-1]
        if not starts_right(f, extension):
            raise forms.ValidationError("This file is not really a " + extension[1:].upper()
                                        + " file. Please save it again and upload that copy.")
        return f


class MeetingForm(forms.ModelForm):
    # the student types one agreed action per line, we turn each line into an Action row
    """The form a student fills in after a meeting: the date, what was discussed and the agreed actions."""
    actions = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}),
                              help_text="One agreed action per line")

    class Meta:
        model = Meeting
        fields = ["held_on", "discussed"]
        widgets = {"held_on": forms.DateInput(attrs={"type": "date"}), "discussed": forms.Textarea(attrs={"rows": 4})}

    def clean_held_on(self):
        """A meeting in the future has not happened, and it would wrongly reset the meeting gap."""
        held_on = self.cleaned_data["held_on"]
        if held_on > timezone.localdate():
            raise forms.ValidationError("Choose today or an earlier date, this meeting has not happened yet.")
        return held_on

    def action_lines(self):
        """Turns the actions box into a list, one action per line, empty lines skipped."""
        return [line.strip() for line in self.cleaned_data.get("actions", "").splitlines() if line.strip()]


class FeedbackForm(forms.ModelForm):
    """The one box a supervisor uses to write feedback to a student."""
    class Meta:
        model = Feedback
        fields = ["text"]
        widgets = {"text": forms.Textarea(attrs={"rows": 3, "aria-label": "Feedback for the student"})}

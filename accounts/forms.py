"""The form on the Add people page."""
from django import forms


class PeopleFileForm(forms.Form):
    """The form on the add people page: one csv file, at most 1 MB."""
    file = forms.FileField(label="CSV file")

    def clean_file(self):
        f = self.cleaned_data["file"]
        if not f.name.lower().endswith(".csv"):
            raise forms.ValidationError("Upload a .csv file. In Excel choose Save As, CSV.")
        if f.size > 1024 * 1024:
            raise forms.ValidationError("The file is too big. The limit is 1 MB.")
        return f

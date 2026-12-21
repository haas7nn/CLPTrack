"""Make the database refuse a second log row for the same email, so it can never be sent twice."""

from django.conf import settings
from django.db import migrations, models


def keep_first_of_each(apps, schema_editor):
    """Before the rule is added, keep only the earliest row of any repeated email so the rule can be applied."""
    Log = apps.get_model("notifications", "NotificationLog")
    seen = set()
    for row in Log.objects.exclude(reference="").order_by("sent_at", "id"):
        key = (row.recipient_id, row.reference)
        if key in seen:
            row.delete()
        else:
            seen.add(key)


class Migration(migrations.Migration):

    dependencies = [
        ('notifications', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(keep_first_of_each, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='notificationlog',
            constraint=models.UniqueConstraint(condition=models.Q(('reference', ''), _negated=True), fields=('recipient', 'reference'), name='one_email_per_reference'),
        ),
    ]

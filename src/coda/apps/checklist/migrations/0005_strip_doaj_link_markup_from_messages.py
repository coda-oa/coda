import re

from django.db import migrations

DOAJ_LINK = re.compile(r'^<a href="([^"]+)">\1</a>$')


def strip_doaj_link_markup(apps, schema_editor):
    CheckRun = apps.get_model("checklist", "CheckRun")
    for run in CheckRun.objects.filter(check_name="DoajCheck").exclude(message=""):
        match = DOAJ_LINK.match(run.message)
        if match:
            run.message = match.group(1)
            run.save(update_fields=["message"])


class Migration(migrations.Migration):

    dependencies = [
        ("checklist", "0004_checkrun_message"),
    ]

    operations = [
        migrations.RunPython(strip_doaj_link_markup, migrations.RunPython.noop),
    ]

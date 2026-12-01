from django.db import migrations


def add_opencostid_link_type(apps, schema_editor):
    ContractLinkType = apps.get_model("contracts", "ContractLinkType")
    ContractLinkType.objects.get_or_create(name="opencostid")


class Migration(migrations.Migration):

    dependencies = [
        ("contracts", "0005_remove_contract_active_status"),
    ]

    operations = [
        migrations.RunPython(add_opencostid_link_type, migrations.RunPython.noop),
    ]

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("doctors", "0002_alter_doctor_hospital"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="availability",
            name="slot_duration",
        ),
    ]

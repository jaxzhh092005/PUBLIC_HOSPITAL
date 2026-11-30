import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("doctors", "0003_remove_availability_slot_duration"),
    ]

    operations = [
        migrations.AddField(
            model_name="availability",
            name="slots",
            field=models.PositiveIntegerField(
                default=30,
                help_text="Number of patients that can be seen during this availability window.",
                validators=[django.core.validators.MinValueValidator(1)],
            ),
        ),
    ]

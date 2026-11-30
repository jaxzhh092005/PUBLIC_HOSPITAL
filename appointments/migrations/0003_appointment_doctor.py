import django.db.models.deletion
from django.db import migrations, models


def link_existing_appointments(apps, schema_editor):
    Appointment = apps.get_model("appointments", "Appointment")
    Doctor = apps.get_model("doctors", "Doctor")
    database = schema_editor.connection.alias

    for doctor in Doctor.objects.using(database).select_related("user").iterator():
        user = doctor.user
        full_name = " ".join(
            part for part in (user.first_name, user.last_name) if part
        ) or user.username
        doctor_name = f"Dr. {full_name}"
        Appointment.objects.using(database).filter(
            doctor_id__isnull=True,
            doctor_name=doctor_name,
        ).update(doctor_id=doctor.pk)


class Migration(migrations.Migration):

    dependencies = [
        ("appointments", "0002_booking_request_fields"),
        ("doctors", "0004_availability_slots"),
    ]

    operations = [
        migrations.AddField(
            model_name="appointment",
            name="doctor",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="appointments",
                to="doctors.doctor",
            ),
        ),
        migrations.RunPython(
            link_existing_appointments,
            migrations.RunPython.noop,
        ),
    ]

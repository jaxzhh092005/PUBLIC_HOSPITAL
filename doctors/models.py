from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from hospitals.models import Hospital


class Doctor(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    hospital = models.ForeignKey(
        Hospital,
        on_delete=models.CASCADE,
        related_name="doctors",
    )
    specialization = models.CharField(max_length=100)
    license_number = models.CharField(max_length=50)

    def __str__(self):
        return f"Dr. {self.user.get_full_name() or self.user.username}"


class Prescription(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Sent"

    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name="prescriptions")
    appointment = models.ForeignKey(
        "appointments.Appointment",
        on_delete=models.CASCADE,
        related_name="prescriptions",
    )
    allergies = models.TextField(blank=True, default="")
    medications = models.JSONField(default=list, blank=True)
    instructions = models.TextField(blank=True, default="")
    diagnosis = models.TextField(blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

class Availability(models.Model):

    DAYS = (
        ('MONDAY', 'Monday'),
        ('TUESDAY', 'Tuesday'),
        ('WEDNESDAY', 'Wednesday'),
        ('THURSDAY', 'Thursday'),
        ('FRIDAY', 'Friday'),
        ('SATURDAY', 'Saturday'),
        ('SUNDAY', 'Sunday'),
    )

    doctor = models.ForeignKey(
        Doctor,
        on_delete=models.CASCADE
    )

    day = models.CharField(
        max_length=20,
        choices=DAYS
    )

    start_time = models.TimeField()

    end_time = models.TimeField()

    slots = models.PositiveIntegerField(
        default=30,
        validators=[MinValueValidator(1)],
        help_text="Number of patients that can be seen during this availability window.",
    )

    def __str__(self):
        return f"{self.doctor} - {self.day}"

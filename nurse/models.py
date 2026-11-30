from django.db import models

from appointments.models import Appointment
from accounts.models import User
from hospitals.models import Hospital
from patients.models import Patient


class Nurse(models.Model):

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE
    )

    hospital = models.ForeignKey(
        Hospital,
        on_delete=models.CASCADE
    )

class VitalSign(models.Model):

    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )

    appointment = models.ForeignKey(
        Appointment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="vitals",
    )

    recorded_by = models.ForeignKey(
        Nurse,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    temperature = models.DecimalField(
        max_digits=5,
        decimal_places=2
    )

    weight = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )

    height = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )

    blood_pressure = models.CharField(
        max_length=20
    )

    pulse_rate = models.IntegerField()

    oxygen = models.IntegerField()

    notes = models.TextField(
        blank=True,
        default="",
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["-created_at"]


class PatientNote(models.Model):
    patient = models.ForeignKey(
        Patient,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    appointment = models.ForeignKey(
        Appointment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    author = models.ForeignKey(
        Nurse,
        on_delete=models.CASCADE,
    )

    text = models.TextField()

    created_at = models.DateTimeField(
        auto_now_add=True
    )
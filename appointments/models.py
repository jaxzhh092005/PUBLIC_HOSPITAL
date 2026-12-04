from django.conf import settings
from django.db import models
from doctors.models import Doctor


class Appointment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        CONFIRMED = "confirmed", "Confirmed"
        CANCELLED = "cancelled", "Cancelled"
        ARRIVED = "arrived", "Arrived"
        COMPLETED = "completed", "Completed"

    # Who can see this booking (set when the patient is logged in)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                             on_delete=models.SET_NULL, related_name="appointments")

    doctor = models.ForeignKey(
        Doctor,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="appointments",
    )
    # Display values retained for historical assignments.
    doctor_name = models.CharField(max_length=120, blank=True)
    doctor_photo = models.ImageField(upload_to="doctor_photos/", blank=True)
    hospital_name = models.CharField(max_length=150, blank=True)

    # Step 1-2
    specialization = models.CharField(max_length=60)
    appointment_date = models.DateField()
    appointment_time = models.TimeField(null=True, blank=True)  # assigned by the hospital

    # Step 3
    last_name = models.CharField(max_length=60)
    first_name = models.CharField(max_length=60)
    middle_name = models.CharField(max_length=60, blank=True)
    suffix = models.CharField(max_length=10, blank=True)
    birthdate = models.DateField()
    gender = models.CharField(max_length=30)
    email = models.EmailField()
    contact_number = models.CharField(max_length=20)
    region = models.CharField(max_length=100)
    province = models.CharField(max_length=100)
    municipality = models.CharField(max_length=100)
    barangay = models.CharField(max_length=80)
    street = models.CharField(max_length=150, blank=True)

    # Step 4
    valid_id = models.FileField(upload_to="appointment_ids/")

    reason = models.CharField(max_length=255, blank=True, default="")
    reschedule_reason = models.CharField(
        max_length=32,
        blank=True,
        choices=(
            ("schedule_conflict", "Schedule conflict"),
            ("personal", "Personal reason"),
            ("transportation", "Transportation issue"),
            ("other", "Other"),
        ),
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    arrival_time = models.DateTimeField(null=True, blank=True)
    is_walk_in = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def title(self):
        return {
            self.Status.CONFIRMED: "Scheduled Check-Up",
            self.Status.CANCELLED: "Cancelled Appointment",
        }.get(self.status, "Appointment Request")

    @property
    def patient_name(self):
        return " ".join(
            part
            for part in (self.first_name, self.middle_name, self.last_name, self.suffix)
            if part
        )

    @property
    def display_name(self):
        if self.user_id:
            return self.user.get_full_name()
        return self.patient_name

    def __str__(self):
        return f"{self.last_name}, {self.first_name} – {self.specialization} on {self.appointment_date}"
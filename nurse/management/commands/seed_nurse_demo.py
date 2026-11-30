from datetime import date, time

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import get_random_string

from appointments.models import Appointment
from doctors.models import Doctor
from hospitals.models import Hospital
from nurse.models import Nurse


class Command(BaseCommand):
    help = "Create or update a Nurse demo account, a doctor, and today's sample appointments."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            help="Password to use for newly created demo accounts; existing passwords are unchanged.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        user_model = get_user_model()
        supplied_password = options["password"]
        generated_passwords = {}
        nurse_password = supplied_password or get_random_string(24)

        nurse_user, created = self._get_or_create_user(
            user_model,
            "demo.nurse",
            nurse_password,
            {
                "email": "demo.nurse@example.test",
                "first_name": "Nia",
                "last_name": "Demo",
                "role": "NURSE",
                "is_active": True,
            },
        )
        if created and not supplied_password:
            generated_passwords[nurse_user.username] = nurse_password

        doctor_password = supplied_password or get_random_string(24)
        doctor_user, created = self._get_or_create_user(
            user_model,
            "demo.doctor",
            doctor_password,
            {
                "email": "demo.doctor@example.test",
                "first_name": "Drew",
                "last_name": "Demo",
                "role": "DOCTOR",
                "is_active": True,
            },
        )
        if created and not supplied_password:
            generated_passwords[doctor_user.username] = doctor_password

        hospital, _ = Hospital.objects.get_or_create(
            name="Nurse Demo Hospital",
            defaults={
                "address": "100 Demo Avenue",
                "phone": "09120000000",
            },
        )
        Nurse.objects.update_or_create(
            user=nurse_user,
            defaults={"hospital": hospital},
        )
        doctor, _ = Doctor.objects.update_or_create(
            user=doctor_user,
            defaults={
                "hospital": hospital,
                "specialization": "Family Medicine",
                "license_number": "DEMO-LIC-001",
            },
        )

        today = timezone.localdate()
        seeded_at = timezone.now()
        appointment_specs = (
            ("pending", "Avery", Appointment.Status.PENDING, time(9, 0), False),
            ("confirmed", "Jordan", Appointment.Status.CONFIRMED, time(10, 0), False),
            ("arrived", "Casey", Appointment.Status.ARRIVED, time(11, 0), False),
            ("walk-in", "Riley", Appointment.Status.ARRIVED, time(12, 0), True),
            ("completed", "Morgan", Appointment.Status.COMPLETED, time(13, 0), False),
            ("cancelled", "Taylor", Appointment.Status.CANCELLED, time(14, 0), False),
        )
        for key, first_name, status, appointment_time, is_walk_in in appointment_specs:
            email = f"demo.{key}@example.test"
            Appointment.objects.update_or_create(
                appointment_date=today,
                email=email,
                defaults={
                    "user": None,
                    "doctor": doctor,
                    "doctor_name": str(doctor),
                    "hospital_name": hospital.name,
                    "specialization": doctor.specialization,
                    "appointment_time": appointment_time,
                    "last_name": "Patient",
                    "first_name": first_name,
                    "birthdate": date(1990, 1, 1),
                    "gender": "Other",
                    "email": email,
                    "contact_number": "09120000000",
                    "region": "Demo Region",
                    "province": "Demo Province",
                    "municipality": "Demo City",
                    "barangay": "Demo Barangay",
                    "valid_id": "",
                    "reason": "Demo appointment",
                    "status": status,
                    "arrival_time": (
                        seeded_at
                        if status in (Appointment.Status.ARRIVED, Appointment.Status.COMPLETED)
                        else None
                    ),
                    "is_walk_in": is_walk_in,
                },
            )

        self.stdout.write(self.style.SUCCESS("Nurse demo data seeded for today."))
        for username, password in generated_passwords.items():
            self.stdout.write(f"Generated password for {username}: {password}")

    @staticmethod
    def _get_or_create_user(user_model, username, password, defaults):
        user = user_model.objects.filter(username=username).first()
        if user is not None:
            changed_fields = []
            for field, value in defaults.items():
                if getattr(user, field) != value:
                    setattr(user, field, value)
                    changed_fields.append(field)
            if changed_fields:
                user.save(update_fields=changed_fields)
            return user, False

        user = user_model.objects.create_user(
            username=username,
            password=password,
            **defaults,
        )
        return user, True

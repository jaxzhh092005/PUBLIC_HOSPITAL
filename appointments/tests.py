from datetime import date, timedelta
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Appointment
from .forms import InformationForm


class AppointmentDisplayNameTests(TestCase):
    def test_display_name_uses_linked_users_full_name(self):
        user = get_user_model().objects.create_user(
            username="ada",
            first_name="Ada",
            last_name="Lovelace",
        )
        appointment = Appointment(
            user=user,
            first_name="Different",
            last_name="Name",
        )

        self.assertEqual(appointment.display_name, "Ada Lovelace")

    def test_display_name_uses_booking_name_without_a_linked_user(self):
        appointment = Appointment(
            first_name="Ada",
            middle_name="Byron",
            last_name="Lovelace",
            suffix="Jr.",
        )

        self.assertEqual(appointment.display_name, "Ada Byron Lovelace Jr.")


class AppointmentStepFlowTests(TestCase):
    def test_completed_booking_redirects_to_nurse_check_in(self):
        patient = get_user_model().objects.create_user(
            username="booking-patient",
            role="PATIENT",
        )
        self.client.force_login(patient)
        session = self.client.session
        session.update(
            {
                "specialization": "Cardiology",
                "appointment_date": (date.today() + timedelta(days=1)).isoformat(),
                "patient_info": {
                    "last_name": "Patient",
                    "first_name": "Test",
                    "middle_name": "",
                    "suffix": "",
                    "birthdate": "1990-05-12",
                    "gender": "Female",
                    "email": "test@example.com",
                    "contact_number": "09123456789",
                    "region": "NCR",
                    "province": "Metro Manila",
                    "municipality": "Manila",
                    "barangay": "Barangay One",
                },
                "valid_id": {"path": "appointment_ids/test-id.png"},
            }
        )
        session.save()

        response = self.client.post(reverse("appointments:step5"))

        self.assertRedirects(
            response,
            reverse("home:home"),
        )
        self.assertTrue(Appointment.objects.filter(first_name="Test").exists())

    def test_review_step_without_session_redirects_to_first_missing_step(self):
        user = get_user_model().objects.create_user(username="patient")
        self.client.force_login(user)

        response = self.client.post(reverse("appointments:step5"))

        self.assertRedirects(response, reverse("appointments:step1"))

    def test_booking_steps_require_login_and_return_to_requested_step(self):
        for step in ("step1", "step2", "step3", "step4", "step5"):
            with self.subTest(step=step):
                step_url = reverse(f"appointments:{step}")
                response = self.client.get(step_url)

                self.assertRedirects(
                    response,
                    f'{reverse("signin:login")}?next={step_url}',
                    fetch_redirect_response=False,
                )

        review_url = reverse("appointments:step5")
        response = self.client.post(review_url)
        self.assertRedirects(
            response,
            f'{reverse("signin:login")}?next={review_url}',
            fetch_redirect_response=False,
        )

    def test_information_step_defaults_region_and_province(self):
        patient = get_user_model().objects.create_user(
            username="location-patient",
            email="location-patient@example.com",
        )
        self.client.force_login(patient)
        session = self.client.session
        session["appointment_date"] = (date.today() + timedelta(days=1)).isoformat()
        session.save()

        response = self.client.get(reverse("appointments:step3"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'region: "CALABARZON"')
        self.assertContains(response, 'province: "QUEZON"')
        self.assertContains(response, "option.value.toLocaleLowerCase()")
        self.assertContains(response, 'value="location-patient@example.com"')

    def test_information_step_prefills_email_from_logged_in_account(self):
        patient = get_user_model().objects.create_user(
            username="email-patient",
            email="login-email@example.com",
        )
        self.client.force_login(patient)
        session = self.client.session
        session["appointment_date"] = (date.today() + timedelta(days=1)).isoformat()
        session["patient_info"] = {
            "last_name": "Patient",
            "first_name": "Test",
            "middle_name": "",
            "suffix": "",
            "birthdate": "1990-05-12",
            "gender": "Female",
            "email": "old-booking-email@example.com",
            "contact_number": "09123456789",
            "region": "CALABARZON",
            "province": "QUEZON",
            "municipality": "Lucena",
            "barangay": "Barangay One",
            "street": "1 Main Street",
        }
        session.save()

        response = self.client.get(reverse("appointments:step3"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="login-email@example.com"')
        self.assertNotContains(response, 'value="old-booking-email@example.com"')

    def test_information_form_rejects_non_digits_in_contact_number(self):
        data = {
            "last_name": "User",
            "first_name": "Test",
            "middle_name": "A",
            "suffix": "",
            "birthdate": "2000-01-01",
            "gender": "Male",
            "email": "test@example.com",
            "region": "NCR",
            "province": "N/A",
            "municipality": "Manila",
            "barangay": "Barangay",
        }

        for number in ("0912345678a", "091234-6789"):
            with self.subTest(number=number):
                form = InformationForm({**data, "contact_number": number})

                self.assertFalse(form.is_valid())
                self.assertIn("contact_number", form.errors)

    def test_information_form_accepts_digits_only_contact_number(self):
        form = InformationForm({
            "last_name": "User",
            "first_name": "Test",
            "middle_name": "A",
            "suffix": "",
            "birthdate": "2000-01-01",
            "gender": "Male",
            "email": "test@example.com",
            "contact_number": "09123456789",
            "region": "NCR",
            "province": "N/A",
            "municipality": "Manila",
            "barangay": "Barangay",
        })

        self.assertTrue(form.is_valid(), form.errors)


class AppointmentAdminWorkspaceTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="workspace-admin",
            email="admin@example.com",
            password="secret123",
        )
        self.client.force_login(self.admin)

    def create_appointment(self, *, first_name, status):
        return Appointment.objects.create(
            specialization="Cardiology",
            appointment_date=date(2026, 12, 4),
            last_name="Patient",
            first_name=first_name,
            birthdate=date(1990, 5, 12),
            gender="Female",
            email=f"{first_name.lower()}@example.com",
            contact_number="09123456789",
            region="NCR",
            province="Metro Manila",
            municipality="Manila",
            barangay="Barangay One",
            street="1 Main Street",
            status=status,
        )

    def test_appointment_list_is_in_custom_workspace_and_filters_results(self):
        match = self.create_appointment(first_name="Alice", status=Appointment.Status.PENDING)
        self.create_appointment(first_name="Morgan", status=Appointment.Status.CONFIRMED)

        response = self.client.get(reverse("admin-appointments"), {
            "q": "Alice",
            "status": Appointment.Status.PENDING,
        })

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "hospital_admin/appointments.html")
        self.assertContains(response, "Alice")
        self.assertNotContains(response, "Morgan")
        self.assertContains(
            response,
            reverse("admin-appointment-detail", args=[match.pk]),
        )
        self.assertNotContains(
            response,
            reverse("admin:appointments_appointment_changelist"),
        )

    def test_appointment_list_shows_delete_action_to_users_with_permission(self):
        appointment = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.PENDING,
        )

        response = self.client.get(reverse("admin-appointments"))

        self.assertContains(
            response,
            reverse("admin-appointment-delete", args=[appointment.pk]),
        )

    def test_admin_can_delete_appointment_from_list(self):
        appointment = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.PENDING,
        )

        response = self.client.post(
            reverse("admin-appointment-delete", args=[appointment.pk]),
            follow=True,
        )

        self.assertRedirects(response, reverse("admin-appointments"))
        self.assertFalse(Appointment.objects.filter(pk=appointment.pk).exists())
        self.assertContains(response, "Appointment deleted.")

    def test_appointment_delete_requires_delete_permission(self):
        appointment = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.PENDING,
        )
        view_permission = Permission.objects.get(
            content_type__app_label="appointments",
            codename="view_appointment",
        )
        staff_user = get_user_model().objects.create_user(
            username="appointment-reader-no-delete",
            password="secret123",
            is_staff=True,
            role="ADMIN",
        )
        staff_user.user_permissions.add(view_permission)
        self.client.force_login(staff_user)

        response = self.client.post(
            reverse("admin-appointment-delete", args=[appointment.pk])
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Appointment.objects.filter(pk=appointment.pk).exists())

    def test_appointment_delete_rejects_get_requests(self):
        appointment = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.PENDING,
        )

        response = self.client.get(
            reverse("admin-appointment-delete", args=[appointment.pk])
        )

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Appointment.objects.filter(pk=appointment.pk).exists())

    def test_appointment_detail_updates_status_and_assignment(self):
        appointment = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.PENDING,
        )

        response = self.client.post(
            reverse("admin-appointment-detail", args=[appointment.pk]),
            {
                "status": Appointment.Status.CONFIRMED,
                "appointment_time": "10:30",
                "doctor_name": "Dr. Lee",
                "hospital_name": "Central Hospital",
            },
        )

        self.assertRedirects(
            response,
            reverse("admin-appointment-detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.CONFIRMED)
        self.assertEqual(appointment.appointment_time.strftime("%H:%M"), "10:30")
        self.assertEqual(appointment.doctor_name, "Dr. Lee")
        self.assertEqual(appointment.hospital_name, "Central Hospital")

    def test_admin_can_preview_uploaded_appointment_id(self):
        appointment = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.PENDING,
        )
        self.client.force_login(self.admin)
        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                appointment.valid_id.save(
                    "patient-id.png",
                    SimpleUploadedFile(
                        "patient-id.png",
                        b"test-image-content",
                        content_type="image/png",
                    ),
                    save=True,
                )

                response = self.client.get(
                    reverse("admin-appointment-valid-id", args=[appointment.pk])
                )

                self.assertEqual(response.status_code, 200)
                self.assertIn("inline", response["Content-Disposition"])
                self.assertEqual(b"".join(response.streaming_content), b"test-image-content")

    def test_admin_appointment_detail_shows_hover_id_preview(self):
        appointment = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.PENDING,
        )
        appointment.valid_id = "appointment_ids/patient-id.png"
        appointment.save(update_fields=("valid_id",))

        response = self.client.get(
            reverse("admin-appointment-detail", args=[appointment.pk])
        )

        self.assertContains(response, 'class="uploaded-id-preview-card"')
        self.assertContains(
            response,
            reverse("admin-appointment-valid-id", args=[appointment.pk]),
        )

    def test_staff_without_appointment_permission_cannot_preview_uploaded_id(self):
        appointment = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.PENDING,
        )
        staff_user = get_user_model().objects.create_user(
            username="appointment-reader-no-permission",
            password="secret123",
            is_staff=True,
            role="ADMIN",
        )
        self.client.force_login(staff_user)

        response = self.client.get(
            reverse("admin-appointment-valid-id", args=[appointment.pk])
        )

        self.assertEqual(response.status_code, 403)

    def test_view_only_staff_cannot_update_appointment(self):
        appointment = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.PENDING,
        )
        view_permission = Permission.objects.get(
            content_type__app_label="appointments",
            codename="view_appointment",
        )
        staff_user = get_user_model().objects.create_user(
            username="appointment-reader",
            password="secret123",
            is_staff=True,
            role="ADMIN",
        )
        staff_user.user_permissions.add(view_permission)
        self.client.force_login(staff_user)

        response = self.client.post(
            reverse("admin-appointment-detail", args=[appointment.pk]),
            {
                "status": Appointment.Status.CONFIRMED,
                "appointment_time": "",
                "doctor_name": "",
                "hospital_name": "",
            },
        )

        self.assertEqual(response.status_code, 403)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.PENDING)

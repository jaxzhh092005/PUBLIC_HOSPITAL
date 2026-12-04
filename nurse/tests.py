from datetime import date, time
from decimal import Decimal
from io import StringIO

from django import forms
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from doctors.models import Doctor
from files.models import MedicalFile
from hospitals.models import Hospital
from patients.models import Patient

from .forms import WalkInAppointmentForm
from .models import Nurse, PatientNote, VitalSign


class NurseViewTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        self.nurse_user = self.user_model.objects.create_user(
            username="nurse",
            email="nurse@example.com",
            password="secret123",
            role="NURSE",
        )
        self.nurse = Nurse.objects.create(user=self.nurse_user, hospital=self.hospital)
        self.doctor_count = 0

    def create_doctor(self, *, hospital=None, username=None, first_name="Morgan"):
        if username is None:
            self.doctor_count += 1
            username = f"doctor-{self.doctor_count}"
        doctor_user = self.user_model.objects.create_user(
            username=username,
            first_name=first_name,
            last_name="Lee",
            role="DOCTOR",
        )
        return Doctor.objects.create(
            user=doctor_user,
            hospital=hospital or self.hospital,
            specialization="Cardiology",
            license_number=f"LIC-{username}",
        )

    def create_appointment(
        self,
        *,
        doctor=None,
        appointment_date=None,
        appointment_time=time(9, 0),
        first_name="Ada",
        status=Appointment.Status.PENDING,
        user=None,
    ):
        doctor = doctor or self.create_doctor()
        return Appointment.objects.create(
            user=user,
            doctor=doctor,
            doctor_name=str(doctor),
            hospital_name=doctor.hospital.name,
            specialization=doctor.specialization,
            appointment_date=appointment_date or timezone.localdate(),
            appointment_time=appointment_time,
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
            valid_id="",
            status=status,
        )

    def test_nurse_routes_require_login(self):
        nurse_urls = self.nurse_urls()
        for url in nurse_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(
                    response,
                    f'{reverse("signin:login")}?next={url}',
                    fetch_redirect_response=False,
                )

    def test_nurse_dashboard_uses_workspace_footer(self):
        self.client.force_login(self.nurse_user)

        response = self.client.get(reverse("nurse:check_in"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="nurse-footer"')
        self.assertContains(response, "Hospital Schedule · Nurse workspace")
        self.assertNotContains(response, 'class="site-footer"')

    def test_walk_in_form_defaults_location_and_uses_location_dropdowns_without_id_upload(self):
        self.client.force_login(self.nurse_user)

        response = self.client.get(reverse("nurse:check_in"))

        self.assertEqual(response.status_code, 200)
        form = response.context["walk_in_form"]
        self.assertEqual(form["region"].value(), "CALABARZON")
        self.assertEqual(form["province"].value(), "QUEZON")
        self.assertIsInstance(form.fields["municipality"].widget, forms.Select)
        self.assertIsInstance(form.fields["barangay"].widget, forms.Select)
        self.assertNotIn("valid_id", form.fields)
        self.assertContains(response, 'maxlength="11"')
        self.assertContains(response, 'value="CALABARZON" selected')
        self.assertContains(response, 'value="QUEZON" selected')
        self.assertNotContains(response, "Upload your Valid ID")

    def nurse_urls(self):
        return (
            reverse("nurse-dashboard"),
            reverse("nurse:dashboard"),
            reverse("nurse:check_in"),
            reverse("nurse:check_in_appointment", args=[1]),
            reverse("nurse:walk_in_create"),
            reverse("nurse:vitals"),
            reverse("nurse:records"),
            reverse("nurse:record_partial", args=[1, "history"]),
            reverse("nurse:record_partial", args=[1, "vitals"]),
            reverse("nurse:record_partial", args=[1, "files"]),
            reverse("nurse:record_partial", args=[1, "notes"]),
            reverse("nurse:patient_note_create", args=[1]),
            reverse("nurse:appointments"),
        )

    def test_patient_and_doctor_users_are_forbidden_from_every_nurse_url(self):
        self.client.raise_request_exception = False

        for role in ("PATIENT", "DOCTOR"):
            user = self.user_model.objects.create_user(
                username=f"{role.lower()}-restricted",
                role=role,
            )
            self.client.force_login(user)
            for url in self.nurse_urls():
                with self.subTest(role=role, url=url):
                    response = self.client.get(url)
                    self.assertEqual(response.status_code, 403)


    def test_check_in_uses_appointment_fields_without_patient_relation(self):
        doctor_user = self.user_model.objects.create_user(
            username="doctor",
            first_name="Morgan",
            last_name="Lee",
            role="DOCTOR",
        )
        doctor = Doctor.objects.create(
            user=doctor_user,
            hospital=self.hospital,
            specialization="Cardiology",
            license_number="LIC-001",
        )
        patient_user = self.user_model.objects.create_user(
            username="patient",
            first_name="Patient",
            last_name="Account",
            role="PATIENT",
        )
        Appointment.objects.create(
            user=patient_user,
            doctor=doctor,
            doctor_name="Dr. Morgan Lee",
            hospital_name=self.hospital.name,
            specialization="Cardiology",
            appointment_date=timezone.localdate(),
            appointment_time=time(9, 0),
            last_name="Patient",
            first_name="Ada",
            birthdate=date(1990, 5, 12),
            gender="Female",
            email="ada@example.com",
            contact_number="09123456789",
            region="NCR",
            province="Metro Manila",
            municipality="Manila",
            barangay="Barangay One",
            valid_id="",
        )
        self.client.force_login(self.nurse_user)

        response = self.client.get(reverse("nurse:check_in"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ada Patient")
        self.assertNotContains(response, "Patient Account")
        self.assertContains(response, "Morgan Lee")

    def test_nurse_workspace_routes_resolve_and_render(self):
        self.client.force_login(self.nurse_user)
        route_sections = (
            ("nurse:check_in", "check-in"),
            ("nurse:vitals", "vitals"),
            ("nurse:records", "records"),
            ("nurse:appointments", "appointments"),
        )

        for route_name, section in route_sections:
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["section"], section)
                self.assertContains(response, 'href="/static/nurse/css/dashboard.css"')
                self.assertContains(response, 'class="nurse-footer"')
                self.assertContains(response, "Nurse workspace</span>")

    def test_nurse_workspace_nav_shows_brand_and_signed_in_nurse(self):
        self.client.force_login(self.nurse_user)

        response = self.client.get(reverse("nurse:check_in"))

        self.assertContains(response, "NURSE")
        self.assertContains(response, "WORKSPACE")
        self.assertContains(response, "RN. nurse")
        self.assertContains(response, 'aria-label="Log out"')
        self.assertNotContains(response, 'aria-label="Settings"')
        self.assertNotContains(response, "DASHBOARD")
        self.assertNotContains(response, f'href="{reverse("nurse:dashboard")}"')

    def test_legacy_nurse_dashboard_routes_redirect_to_check_in(self):
        self.client.force_login(self.nurse_user)

        for route_name in ("nurse-dashboard", "nurse:dashboard"):
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertRedirects(
                    response,
                    reverse("nurse:check_in"),
                    fetch_redirect_response=False,
                )

    def test_nurse_login_redirects_to_check_in(self):
        response = self.client.post(
            reverse("signin:login"),
            {"email": "nurse@example.com", "password": "secret123"},
        )

        self.assertRedirects(
            response,
            reverse("nurse:check_in"),
            fetch_redirect_response=False,
        )

    def test_unassigned_nurse_login_still_lands_on_check_in(self):
        unassigned_nurse = self.user_model.objects.create_user(
            username="unassigned-nurse",
            email="unassigned-nurse@example.com",
            password="secret123",
            role="NURSE",
        )

        response = self.client.post(
            reverse("signin:login"),
            {"email": unassigned_nurse.email, "password": "secret123"},
        )

        self.assertRedirects(
            response,
            reverse("nurse:check_in"),
            fetch_redirect_response=False,
        )
        check_in_response = self.client.get(response.url)
        self.assertEqual(check_in_response.status_code, 200)
        self.assertContains(check_in_response, "CHECK-IN")
        self.assertNotContains(check_in_response, "DASHBOARD")

    def test_unassigned_nurse_pages_render_their_matching_templates(self):
        unassigned_nurse = self.user_model.objects.create_user(
            username="unassigned-nurse",
            role="NURSE",
        )
        self.client.force_login(unassigned_nurse)

        route_templates = (
            ("nurse:check_in", "nurse/check_in.html"),
            ("nurse:vitals", "nurse/vitals.html"),
            ("nurse:records", "nurse/records.html"),
            ("nurse:appointments", "nurse/appointments.html"),
        )
        for route_name, template_name in route_templates:
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, template_name)
                self.assertNotContains(
                    response,
                    "Ask an administrator to link your account to a hospital",
                )

    def test_landing_topbar_links_nurses_to_the_nurse_workspace(self):
        self.client.force_login(self.nurse_user)

        response = self.client.get(reverse("landing"))

        self.assertContains(
            response,
            f'href="{reverse("nurse:check_in")}">NURSE WORKSPACE</a>',
        )

    def test_check_in_shows_confirmed_appointments_from_all_dates_for_nurses_hospital(self):
        today = timezone.localdate()
        today_appointment = self.create_appointment(first_name="Today")
        self.create_appointment(
            first_name="Tomorrow",
            appointment_date=today + timezone.timedelta(days=1),
        )
        past_confirmed = self.create_appointment(
            first_name="Past Confirmed",
            status=Appointment.Status.CONFIRMED,
            appointment_date=today - timezone.timedelta(days=1),
        )
        past_confirmed.doctor = None
        past_confirmed.save(update_fields=("doctor",))
        future_confirmed = self.create_appointment(
            first_name="Future Confirmed",
            status=Appointment.Status.CONFIRMED,
            appointment_date=today + timezone.timedelta(days=14),
        )
        other_hospital = Hospital.objects.create(
            name="Other Hospital",
            address="Other Street",
            phone="987654321",
        )
        self.create_appointment(
            doctor=self.create_doctor(hospital=other_hospital, username="other-doctor"),
            first_name="Other Hospital Patient",
        )
        self.client.force_login(self.nurse_user)

        response = self.client.get(reverse("nurse:check_in"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="nurse-card nurse-checkin-workspace"')
        self.assertContains(response, "<th scope=\"col\">Patients</th>")
        self.assertContains(response, "Search appointments")
        self.assertContains(response, "Today")
        self.assertContains(response, "Past Confirmed Patient")
        self.assertContains(response, "Future Confirmed Patient")
        self.assertContains(response, "Not today")
        self.assertContains(response, "Check in")
        self.assertNotContains(response, "Tomorrow")
        self.assertNotContains(response, "Other Hospital Patient")
        self.assertEqual(
            {appointment.pk for appointment in response.context["appointments"]},
            {today_appointment.pk, past_confirmed.pk, future_confirmed.pk},
        )

    def test_check_in_uses_name_entered_on_appointment_form(self):
        patient_user = self.user_model.objects.create_user(
            username="checkin-patient",
            first_name="Account",
            last_name="Name",
        )
        self.create_appointment(first_name="Booking", user=patient_user)
        self.client.force_login(self.nurse_user)

        response = self.client.get(reverse("nurse:check_in"))

        self.assertContains(response, "Booking Patient")
        self.assertNotContains(response, "Account Name")

    def test_check_in_search_finds_confirmed_dates_but_keeps_actions_today_only(self):
        today = timezone.localdate()
        historical = self.create_appointment(
            first_name="Searchable",
            status=Appointment.Status.CONFIRMED,
            appointment_date=today - timezone.timedelta(days=14),
        )
        historical.doctor = None
        historical.save(update_fields=("doctor",))
        future = self.create_appointment(
            first_name="Searchable Future",
            status=Appointment.Status.CONFIRMED,
            appointment_date=today + timezone.timedelta(days=14),
        )
        other_hospital = Hospital.objects.create(
            name="Other Hospital",
            address="Other Street",
            phone="987654321",
        )
        other_hospital_appointment = self.create_appointment(
            doctor=self.create_doctor(hospital=other_hospital, username="other-doctor"),
            first_name="Searchable Other Hospital",
            status=Appointment.Status.CONFIRMED,
        )
        other_hospital_appointment.doctor = None
        other_hospital_appointment.save(update_fields=("doctor",))
        self.client.force_login(self.nurse_user)

        response = self.client.get(reverse("nurse:check_in"), {"q": "Searchable"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {appointment.pk for appointment in response.context["appointments"]},
            {historical.pk, future.pk},
        )
        self.assertContains(response, "Searchable Patient")
        self.assertContains(response, "Searchable Future Patient")
        self.assertContains(response, "Not today")
        self.assertNotContains(response, "Searchable Other Hospital Patient")
        self.assertNotContains(
            response,
            reverse("nurse:check_in_appointment", args=[historical.pk]),
        )

        response = self.client.post(
            reverse("nurse:check_in_appointment", args=[historical.pk]),
        )
        self.assertEqual(response.status_code, 404)

    def test_check_in_post_marks_appointment_arrived(self):
        appointment = self.create_appointment()
        self.client.force_login(self.nurse_user)

        response = self.client.post(
            reverse("nurse:check_in_appointment", args=[appointment.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], Appointment.Status.ARRIVED)
        self.assertEqual(response.json()["message"], "Patient has been check-in.")
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.ARRIVED)
        self.assertIsNotNone(appointment.arrival_time)

    def test_confirmed_appointment_can_be_checked_in(self):
        appointment = self.create_appointment(status=Appointment.Status.CONFIRMED)
        appointment.doctor = None
        appointment.save(update_fields=("doctor",))
        self.client.force_login(self.nurse_user)

        response = self.client.post(
            reverse("nurse:check_in_appointment", args=[appointment.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.ARRIVED)

    def test_check_in_cannot_update_another_hospitals_appointment(self):
        other_hospital = Hospital.objects.create(
            name="Other Hospital",
            address="Other Street",
            phone="987654321",
        )
        appointment = self.create_appointment(
            doctor=self.create_doctor(hospital=other_hospital, username="other-doctor"),
        )
        self.client.force_login(self.nurse_user)
        self.client.raise_request_exception = False

        response = self.client.post(
            reverse("nurse:check_in_appointment", args=[appointment.pk]),
        )

        self.assertEqual(response.status_code, 404)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.PENDING)

    def test_walk_in_form_creates_arrived_appointment_with_no_user(self):
        doctor = self.create_doctor()
        self.client.force_login(self.nurse_user)

        response = self.client.post(
            reverse("nurse:walk_in_create"),
            {
                "patient_name": "Taylor Patient",
                "doctor": doctor.pk,
                "birthdate": "1990-05-12",
                "gender": "Female",
                "email": "taylor@example.com",
                "contact_number": "09123456789",
                "region": "CALABARZON",
                "province": "QUEZON",
                "municipality": "Lucena",
                "barangay": "Barangay One",
            },
        )

        self.assertRedirects(response, reverse("nurse:check_in"))
        appointment = Appointment.objects.get(first_name="Taylor")
        self.assertIsNone(appointment.user)
        self.assertEqual(appointment.doctor, doctor)
        self.assertTrue(appointment.is_walk_in)
        self.assertEqual(appointment.status, Appointment.Status.ARRIVED)
        self.assertIsNotNone(appointment.arrival_time)
        self.assertEqual(appointment.valid_id.name, "")

    def test_walk_in_form_rejects_contact_numbers_longer_than_11_digits(self):
        doctor = self.create_doctor()
        form = WalkInAppointmentForm(
            {
                "patient_name": "Taylor Patient",
                "doctor": doctor.pk,
                "birthdate": "1990-05-12",
                "gender": "Female",
                "email": "taylor@example.com",
                "contact_number": "091234567890",
                "region": "CALABARZON",
                "province": "QUEZON",
                "municipality": "Lucena",
                "barangay": "Barangay One",
            },
            nurse=self.nurse,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("contact_number", form.errors)

    def test_appointments_tabs_filter_and_modal_displays_latest_vitals(self):
        today_appointment = self.create_appointment(
            first_name="Today",
            status=Appointment.Status.ARRIVED,
        )
        self.create_appointment(
            first_name="Future",
            appointment_date=timezone.localdate() + timezone.timedelta(days=1),
        )
        self.create_appointment(
            first_name="Completed",
            appointment_date=timezone.localdate() - timezone.timedelta(days=1),
            status=Appointment.Status.COMPLETED,
        )
        VitalSign.objects.create(
            appointment=today_appointment,
            recorded_by=self.nurse,
            temperature="36.50",
            blood_pressure="120/80",
            pulse_rate=70,
            oxygen=98,
        )
        latest_vital = VitalSign.objects.create(
            appointment=today_appointment,
            recorded_by=self.nurse,
            temperature="37.25",
            blood_pressure="118/78",
            pulse_rate=72,
            oxygen=99,
        )
        self.client.force_login(self.nurse_user)

        today_response = self.client.get(reverse("nurse:appointments"), {"tab": "today"})
        upcoming_response = self.client.get(reverse("nurse:appointments"), {"tab": "upcoming"})
        completed_response = self.client.get(reverse("nurse:appointments"), {"tab": "completed"})

        self.assertContains(today_response, "Today")
        for column in ("Time", "Patient", "Doctor", "Status", "View"):
            with self.subTest(column=column):
                self.assertContains(today_response, f">{column}</th>")
        self.assertContains(today_response, f"{latest_vital.temperature}")
        self.assertNotContains(today_response, "Future")
        self.assertContains(upcoming_response, "Future")
        self.assertContains(completed_response, "Completed")
        self.assertEqual(
            list(today_response.context["appointments"].values_list("first_name", flat=True)),
            ["Today"],
        )
        self.assertEqual(
            list(upcoming_response.context["appointments"].values_list("first_name", flat=True)),
            ["Future"],
        )
        self.assertEqual(
            list(completed_response.context["appointments"].values_list("first_name", flat=True)),
            ["Completed"],
        )

    def test_appointments_page_shows_name_entered_on_booking_form(self):
        patient_user = self.user_model.objects.create_user(
            username="appointment-patient",
            first_name="Account",
            last_name="Name",
        )
        self.create_appointment(
            first_name="Booking",
            user=patient_user,
        )
        self.client.force_login(self.nurse_user)

        response = self.client.get(reverse("nurse:appointments"), {"tab": "today"})

        self.assertContains(response, "Booking Patient")
        self.assertNotContains(response, "Account Name")

    def test_appointments_empty_state_matches_doctor_card_layout(self):
        self.client.force_login(self.nurse_user)

        response = self.client.get(reverse("nurse:appointments"))

        self.assertContains(response, 'class="nurse-card nurse-appointments-card"')
        self.assertContains(response, "nurse-appointments-empty")
        self.assertContains(response, "No appointments in this list")
        self.assertContains(response, "Appointments assigned to you will appear here.")
        self.assertNotContains(response, 'class="nurse-table nurse-appointments-table"')

    def test_vitals_page_shows_only_todays_arrivals_and_selects_requested_appointment(self):
        arrived = self.create_appointment(status=Appointment.Status.ARRIVED)
        self.create_appointment(status=Appointment.Status.PENDING, first_name="Not Arrived")
        self.create_appointment(
            status=Appointment.Status.ARRIVED,
            first_name="Yesterday",
            appointment_date=timezone.localdate() - timezone.timedelta(days=1),
        )
        self.client.force_login(self.nurse_user)

        response = self.client.get(
            reverse("nurse:vitals"),
            {"appointment": arrived.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="nurse-card nurse-vitals-workspace"')
        self.assertContains(response, "Record measurements for patients who have arrived")
        self.assertContains(response, "AGE |")
        self.assertContains(response, f"Visit {arrived.pk}")
        self.assertContains(response, 'placeholder="mmHg"')
        self.assertContains(response, "Arrived -")
        self.assertContains(response, f'data-appointment-id="{arrived.pk}"')
        self.assertContains(response, "is-selected")
        self.assertNotContains(response, "Not Arrived")
        self.assertNotContains(response, "Yesterday")

    def test_vitals_save_links_nurse_appointment_and_patient(self):
        patient_user = self.user_model.objects.create_user(
            username="vitals-patient",
            first_name="Vitals",
            last_name="Patient",
        )
        patient = Patient.objects.create(
            user=patient_user,
            birthdate=date(1990, 5, 12),
            gender="Female",
            mobile="09123456789",
            address="Main Street",
            emergency_contact="Relative",
        )
        appointment = self.create_appointment(
            status=Appointment.Status.ARRIVED,
            user=patient_user,
        )
        self.client.force_login(self.nurse_user)

        response = self.client.post(
            reverse("nurse:vitals"),
            {
                "appointment": appointment.pk,
                "blood_pressure": "120/80",
                "pulse_rate": "72",
                "temperature": "36.75",
                "oxygen": "98",
                "weight": "68.40",
                "height": "170.20",
                "notes": "Follow-up with doctor.",
            },
        )

        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.CONFIRMED)
        self.assertRedirects(response, reverse("nurse:vitals"))
        vital = VitalSign.objects.get(appointment=appointment)
        self.assertEqual(vital.recorded_by, self.nurse)
        self.assertEqual(vital.patient, patient)
        self.assertEqual(vital.weight, Decimal("68.40"))
        self.assertEqual(vital.height, Decimal("170.20"))
        self.assertEqual(vital.notes, "Follow-up with doctor.")
        check_in_response = self.client.get(reverse("nurse:check_in"))
        records_url = f'{reverse("nurse:records")}?appointment={appointment.pk}&amp;tab=vitals'
        self.assertContains(check_in_response, f'href="{records_url}">Open</a>')
        self.assertNotContains(
            check_in_response,
            f'href="{reverse("nurse:vitals")}?appointment={appointment.pk}">Take Vitals</a>',
        )
        records_response = self.client.get(
            reverse("nurse:records"),
            {"appointment": appointment.pk, "tab": "vitals"},
        )
        self.assertEqual(records_response.status_code, 200)
        self.assertEqual(records_response.context["tab"], "vitals")

    def test_vitals_for_walk_in_keeps_patient_null(self):
        appointment = self.create_appointment(status=Appointment.Status.ARRIVED)
        self.client.force_login(self.nurse_user)

        response = self.client.post(
            reverse("nurse:vitals"),
            {
                "appointment": appointment.pk,
                "blood_pressure": "120/80",
                "pulse_rate": "72",
                "temperature": "36.75",
                "oxygen": "98",
                "weight": "",
                "height": "",
                "notes": "",
            },
        )

        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.CONFIRMED)
        self.assertRedirects(response, reverse("nurse:vitals"))
        vital = VitalSign.objects.get(appointment=appointment)
        self.assertIsNone(vital.patient)
        self.assertEqual(vital.recorded_by, self.nurse)

    def test_vitals_form_reports_out_of_range_values_inline(self):
        appointment = self.create_appointment(status=Appointment.Status.ARRIVED)
        self.client.force_login(self.nurse_user)

        response = self.client.post(
            reverse("nurse:vitals"),
            {
                "appointment": appointment.pk,
                "blood_pressure": "20/500",
                "pulse_rate": "0",
                "temperature": "46",
                "oxygen": "101",
                "weight": "0",
                "height": "301",
                "notes": "",
            },
        )

        self.assertEqual(response.status_code, 400)
        form = response.context["vital_form"]
        for field in ("blood_pressure", "pulse_rate", "temperature", "oxygen", "weight", "height"):
            with self.subTest(field=field):
                self.assertIn(field, form.errors)

    def test_records_searches_arrivals_and_loads_patient_files_partial(self):
        patient_user = self.user_model.objects.create_user(
            username="records-patient",
            first_name="Records",
            last_name="Patient",
        )
        patient = Patient.objects.create(
            user=patient_user,
            birthdate=date(1990, 5, 12),
            gender="Female",
            mobile="09123456789",
            address="Main Street",
            emergency_contact="Relative",
        )
        appointment = self.create_appointment(
            status=Appointment.Status.ARRIVED,
            user=patient_user,
        )
        MedicalFile.objects.create(
            patient=patient,
            file_type="LAB",
            document="medical_files/lab-result.pdf",
        )
        self.client.force_login(self.nurse_user)

        response = self.client.get(
            reverse("nurse:records"),
            {"appointment": appointment.pk},
        )
        files_response = self.client.get(
            reverse("nurse:record_partial", args=[appointment.pk, "files"]),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="nurse-card nurse-records-workspace"')
        self.assertContains(response, "Search Patients")
        self.assertContains(response, "Age / ID")
        self.assertContains(response, "History")
        self.assertContains(response, "Vitals")
        self.assertContains(response, "Files")
        self.assertContains(response, "Notes")
        self.assertContains(response, "is-selected")
        self.assertEqual(response.context["patient"], patient)
        self.assertContains(files_response, "Lab Result")
        self.assertContains(files_response, "lab-result.pdf")

    def test_records_lists_all_patients_and_keeps_history_with_matching_name(self):
        patient_user = self.user_model.objects.create_user(
            username="shared-booking-account",
            first_name="Account",
            last_name="Holder",
        )
        current_visit = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.ARRIVED,
            user=patient_user,
        )
        previous_visit = self.create_appointment(
            first_name="Alice",
            status=Appointment.Status.COMPLETED,
            appointment_date=timezone.localdate() - timezone.timedelta(days=1),
            user=patient_user,
        )
        other_patient_visit = self.create_appointment(
            first_name="Bob",
            status=Appointment.Status.CONFIRMED,
            user=patient_user,
        )
        other_patient_vital = VitalSign.objects.create(
            appointment=other_patient_visit,
            recorded_by=self.nurse,
            temperature="36.50",
            blood_pressure="120/80",
            pulse_rate=70,
            oxygen=98,
        )
        other_patient_note = PatientNote.objects.create(
            appointment=other_patient_visit,
            author=self.nurse,
            text="This note belongs to Bob.",
        )
        self.client.force_login(self.nurse_user)

        response = self.client.get(
            reverse("nurse:records"),
            {"appointment": current_visit.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Alice Patient")
        self.assertContains(response, "Bob Patient")
        self.assertEqual(len(response.context["patient_appointments"]), 2)
        self.assertSetEqual(
            {visit.pk for visit in response.context["history"]},
            {current_visit.pk, previous_visit.pk},
        )
        self.assertNotIn(other_patient_vital, response.context["vitals"])
        self.assertNotIn(other_patient_note, response.context["notes"])

    def test_record_note_is_saved_with_nurse_patient_and_appointment(self):
        patient_user = self.user_model.objects.create_user(
            username="note-patient",
            first_name="Note",
            last_name="Patient",
        )
        patient = Patient.objects.create(
            user=patient_user,
            birthdate=date(1990, 5, 12),
            gender="Female",
            mobile="09123456789",
            address="Main Street",
            emergency_contact="Relative",
        )
        appointment = self.create_appointment(
            status=Appointment.Status.ARRIVED,
            user=patient_user,
        )
        self.client.force_login(self.nurse_user)

        response = self.client.post(
            reverse("nurse:patient_note_create", args=[appointment.pk]),
            {"text": "Patient reports feeling better."},
        )

        self.assertRedirects(
            response,
            f'{reverse("nurse:records")}?appointment={appointment.pk}&tab=notes',
        )
        note = PatientNote.objects.get(appointment=appointment)
        self.assertEqual(note.patient, patient)
        self.assertEqual(note.author, self.nurse)
        self.assertEqual(note.text, "Patient reports feeling better.")

    def test_seed_nurse_demo_creates_related_demo_records_idempotently(self):
        output = StringIO()

        call_command("seed_nurse_demo", stdout=output)
        call_command("seed_nurse_demo", stdout=StringIO())

        nurse_user = self.user_model.objects.get(username="demo.nurse")
        doctor_user = self.user_model.objects.get(username="demo.doctor")
        nurse = Nurse.objects.get(user=nurse_user)
        doctor = Doctor.objects.get(user=doctor_user)
        appointments = Appointment.objects.filter(
            email__endswith="@example.test",
            appointment_date=timezone.localdate(),
        )

        self.assertEqual(nurse_user.role, "NURSE")
        self.assertEqual(doctor_user.role, "DOCTOR")
        self.assertEqual(nurse.hospital, doctor.hospital)
        self.assertEqual(appointments.count(), 6)
        self.assertSetEqual(
            set(appointments.values_list("status", flat=True)),
            {
                Appointment.Status.PENDING,
                Appointment.Status.CONFIRMED,
                Appointment.Status.ARRIVED,
                Appointment.Status.COMPLETED,
                Appointment.Status.CANCELLED,
            },
        )
        self.assertTrue(appointments.filter(is_walk_in=True, user__isnull=True).exists())
        self.assertIn("seeded", output.getvalue().lower())

    def test_each_record_tab_is_available_as_a_protected_partial(self):
        patient_user = self.user_model.objects.create_user(
            username="partial-patient",
            first_name="Partial",
            last_name="Patient",
        )
        patient = Patient.objects.create(
            user=patient_user,
            birthdate=date(1990, 5, 12),
            gender="Female",
            mobile="09123456789",
            address="Main Street",
            emergency_contact="Relative",
        )
        appointment = self.create_appointment(
            status=Appointment.Status.ARRIVED,
            user=patient_user,
        )
        VitalSign.objects.create(
            patient=patient,
            appointment=appointment,
            recorded_by=self.nurse,
            temperature="36.50",
            blood_pressure="120/80",
            pulse_rate=70,
            oxygen=98,
        )
        PatientNote.objects.create(
            patient=patient,
            appointment=appointment,
            author=self.nurse,
            text="Follow-up note.",
        )
        self.client.force_login(self.nurse_user)

        expected_content = {
            "history": "Cardiology",
            "vitals": "120/80",
            "files": "No files are linked",
            "notes": "Follow-up note.",
        }
        for tab, expected in expected_content.items():
            with self.subTest(tab=tab):
                response = self.client.get(
                    reverse("nurse:record_partial", args=[appointment.pk, tab]),
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected)

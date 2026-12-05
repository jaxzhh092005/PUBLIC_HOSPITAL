from datetime import date, time, timedelta
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from hospitals.models import Hospital
from nurse.models import PatientNote, VitalSign
from .models import Availability, Doctor


class DoctorListTests(TestCase):
    def test_doctors_page_lists_doctors_and_uses_shared_navbar(self):
        user = get_user_model().objects.create_user(
            username="doctor",
            first_name="Morgan",
            last_name="Lee",
        )
        hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        doctor = Doctor.objects.create(
            user=user,
            hospital=hospital,
            specialization="Cardiology",
            license_number="LIC-001",
        )

        response = self.client.get(reverse("doctors:list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Dr. Morgan Lee")
        self.assertContains(response, "Cardiology")
        self.assertContains(response, "Weekly availability")
        self.assertContains(response, reverse("doctors:profile", args=[doctor.pk]))
        self.assertContains(
            response,
            reverse("appointments:doctor", args=[doctor.pk]),
        )
        self.assertContains(response, reverse("doctors:list"))
        self.assertContains(response, 'aria-current="page"', count=1)

    def test_doctor_profile_shows_doctor_and_weekly_availability(self):
        user = get_user_model().objects.create_user(
            username="doctor",
            first_name="Morgan",
            last_name="Lee",
        )
        hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        doctor = Doctor.objects.create(
            user=user,
            hospital=hospital,
            specialization="Cardiology",
            license_number="LIC-001",
        )
        Availability.objects.create(
            doctor=doctor,
            day="MONDAY",
            start_time=time(9, 0),
            end_time=time(12, 0),
        )

        response = self.client.get(reverse("doctors:profile", args=[doctor.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Dr. Morgan Lee")
        self.assertContains(response, "Central Hospital")
        self.assertContains(response, "Monday")
        self.assertContains(response, "9:00 AM")

    def test_book_appointment_starts_selected_doctor_schedule_flow(self):
        user = get_user_model().objects.create_user(
            username="morgan",
            first_name="Morgan",
            last_name="Lee",
        )
        hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        doctor = Doctor.objects.create(
            user=user,
            hospital=hospital,
            specialization="Cardiology",
            license_number="LIC-001",
        )
        Availability.objects.create(
            doctor=doctor,
            day="THURSDAY",
            start_time=time(9, 0),
            end_time=time(12, 0),
            slots=1,
        )
        self.client.force_login(
            get_user_model().objects.create_user(username="patient")
        )

        list_response = self.client.get(reverse("doctors:list"))
        self.assertContains(
            list_response,
            reverse("appointments:doctor", args=[doctor.pk]),
        )

        response = self.client.get(reverse("appointments:doctor", args=[doctor.pk]))
        self.assertRedirects(response, reverse("appointments:step1"))

        response = self.client.get(reverse("appointments:step1"))
        self.assertContains(response, "Dr. Morgan Lee")
        self.assertContains(response, "Cardiology")
        self.assertNotContains(response, 'name="specialization"')

        response = self.client.post(reverse("appointments:step1"))
        self.assertRedirects(response, reverse("appointments:step2"))

        response = self.client.get(reverse("appointments:step2"))
        self.assertContains(response, "Weekly Availability")
        self.assertContains(response, "Thursday: 9:00 AM–12:00 PM")
        self.assertContains(response, "Availability")
        self.assertContains(response, "appointments/js/slot-availability.js")

        thursday = next(
            timezone.localdate() + timedelta(days=offset)
            for offset in range(1, 8)
            if (timezone.localdate() + timedelta(days=offset)).strftime("%A") == "Thursday"
        )
        unavailable_date = next(
            timezone.localdate() + timedelta(days=offset)
            for offset in range(1, 8)
            if (timezone.localdate() + timedelta(days=offset)).strftime("%A") != "Thursday"
        )
        slots_url = reverse("appointments:doctor_slots", args=[doctor.pk])
        slots_response = self.client.get(slots_url, {"date": thursday.isoformat()})
        self.assertEqual(slots_response.json()["remaining_slots"], 1)

        response = self.client.post(
            reverse("appointments:step2"),
            {"date": unavailable_date.isoformat()},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please choose a day when this doctor is available.")

        response = self.client.post(
            reverse("appointments:step2"),
            {"date": thursday.isoformat()},
        )
        self.assertRedirects(response, reverse("appointments:step3"))

        session = self.client.session
        session["appointment_date"] = thursday.isoformat()
        session["patient_info"] = {
            "first_name": "Taylor",
            "last_name": "Patient",
            "birthdate": "1990-01-01",
            "gender": "Other",
            "email": "taylor@example.com",
            "contact_number": "09123456789",
            "region": "NCR",
            "province": "Metro Manila",
            "municipality": "Manila",
            "barangay": "Barangay One",
            "street": "1 Main Street",
        }
        session["valid_id"] = {
            "path": "appointment_ids/test.png",
            "name": "test.png",
        }
        session.save()

        response = self.client.post(reverse("appointments:step5"))
        self.assertRedirects(response, reverse("home:home"))
        appointment = Appointment.objects.get(first_name="Taylor")
        self.assertEqual(appointment.doctor, doctor)
        self.assertEqual(appointment.doctor_name, "Dr. Morgan Lee")
        self.assertEqual(appointment.hospital_name, "Central Hospital")
        slots_response = self.client.get(slots_url, {"date": thursday.isoformat()})
        self.assertEqual(slots_response.json()["remaining_slots"], 0)

        self.client.get(reverse("appointments:doctor", args=[doctor.pk]))
        self.client.post(reverse("appointments:step1"))
        full_date_response = self.client.post(
            reverse("appointments:step2"),
            {"date": thursday.isoformat()},
        )
        self.assertEqual(full_date_response.status_code, 200)
        self.assertContains(
            full_date_response,
            "This doctor has no appointment slots left on the selected date.",
        )

    def test_doctor_list_searches_by_specialization(self):
        hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        card_user = get_user_model().objects.create_user(username="cardiology")
        neuro_user = get_user_model().objects.create_user(username="neurology")
        Doctor.objects.create(
            user=card_user,
            hospital=hospital,
            specialization="Cardiology",
            license_number="LIC-CARD",
        )
        Doctor.objects.create(
            user=neuro_user,
            hospital=hospital,
            specialization="Neurology",
            license_number="LIC-NEUR",
        )

        response = self.client.get(
            reverse("doctors:list"),
            {"q": "Cardiology"},
        )

        self.assertContains(response, "Dr. cardiology")
        self.assertNotContains(response, "Dr. neurology")

    def test_public_doctor_list_filters_by_specialty_from_category_link(self):
        hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        endocrinologist = get_user_model().objects.create_user(
            username="endocrinologist",
        )
        cardiologist = get_user_model().objects.create_user(username="cardiologist")
        Doctor.objects.create(
            user=endocrinologist,
            hospital=hospital,
            specialization="Endocrinology",
            license_number="LIC-ENDO",
        )
        Doctor.objects.create(
            user=cardiologist,
            hospital=hospital,
            specialization="Cardiology",
            license_number="LIC-CARD",
        )

        response = self.client.get(
            reverse("doctors:list"),
            {"specialty": "Endocrinology"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Dr. endocrinologist")
        self.assertNotContains(response, "Dr. cardiologist")
        self.assertContains(response, 'name="specialty" value="Endocrinology"')

    def test_ent_search_matches_full_specialization_name(self):
        hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        ent_user = get_user_model().objects.create_user(username="ent-doctor")
        other_user = get_user_model().objects.create_user(username="other-doctor")
        Doctor.objects.create(
            user=ent_user,
            hospital=hospital,
            specialization="Ear, Nose & Throat",
            license_number="LIC-ENT",
        )
        Doctor.objects.create(
            user=other_user,
            hospital=hospital,
            specialization="Neurology",
            license_number="LIC-NEUR",
        )

        response = self.client.get(
            reverse("doctors:list"),
            {"specialty": "ENT"},
        )

        self.assertContains(response, "Dr. ent-doctor")
        self.assertNotContains(response, "Dr. other-doctor")

    def test_doctor_list_paginates_and_keeps_specialty_filter(self):
        hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        for index in range(7):
            user = get_user_model().objects.create_user(
                username=f"general-doctor-{index}",
            )
            Doctor.objects.create(
                user=user,
                hospital=hospital,
                specialization="General Medicine",
                license_number=f"LIC-GEN-{index}",
            )

        response = self.client.get(
            reverse("doctors:list"),
            {"specialty": "General Medicine"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page_obj"].number, 1)
        self.assertEqual(len(response.context["doctors"]), 4)
        self.assertContains(
            response,
            'href="?specialty=General+Medicine&amp;page=2"',
        )

        response = self.client.get(
            reverse("doctors:list"),
            {"specialty": "General Medicine", "page": 2},
        )

        self.assertEqual(response.context["page_obj"].number, 2)
        self.assertEqual(len(response.context["doctors"]), 3)
        self.assertContains(
            response,
            'href="?specialty=General+Medicine&amp;page=1"',
        )


class DoctorPortalTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="morgan.lee",
            email="morgan@example.com",
            password="DoctorPass!9284",
            first_name="Morgan",
            last_name="Lee",
            role="DOCTOR",
        )
        self.hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        self.doctor = Doctor.objects.create(
            user=self.user,
            hospital=self.hospital,
            specialization="Cardiology",
            license_number="LIC-001",
        )

    def create_appointment(self, **overrides):
        values = {
            "specialization": self.doctor.specialization,
            "appointment_date": timezone.localdate(),
            "last_name": "Patient",
            "first_name": "Taylor",
            "birthdate": date(1990, 1, 1),
            "gender": "Other",
            "email": "taylor@example.com",
            "contact_number": "09123456789",
            "region": "Region",
            "province": "Province",
            "municipality": "Town",
            "barangay": "Barangay",
            "street": "Main Street",
            "valid_id": "appointment_ids/test.png",
            "hospital_name": self.hospital.name,
        }
        values.update(overrides)
        return Appointment.objects.create(**values)

    def test_doctor_login_redirects_to_doctor_workspace(self):
        response = self.client.post(reverse("signin:login"), {
            "email": "morgan@example.com",
            "password": "DoctorPass!9284",
        })

        self.assertRedirects(response, reverse("doctor-dashboard"))

    def test_doctor_workspace_renders_each_section(self):
        self.client.force_login(self.user)
        for section, title in (
            ("appointments", "Appointments"),
            ("records", "Patient records"),
            ("queue", "Consult queue"),
            ("availability", "Availability"),
        ):
            with self.subTest(section=section):
                response = self.client.get(
                    reverse("doctor-dashboard"),
                    {"section": section},
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, title)
                self.assertContains(response, "doctors/css/portal.css")

    def test_records_lists_only_patients_with_recorded_vitals(self):
        with_vitals = self.create_appointment(
            doctor_name=f"Dr. {self.user.get_full_name()}",
            first_name="Vitals",
            last_name="Patient",
        )
        self.create_appointment(
            doctor_name=f"Dr. {self.user.get_full_name()}",
            first_name="No",
            last_name="Vitals",
        )
        VitalSign.objects.create(
            appointment=with_vitals,
            temperature=36.75,
            blood_pressure="120/80",
            pulse_rate=72,
            oxygen=98,
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "records"},
        )

        self.assertContains(response, "Vitals Patient")
        self.assertNotContains(response, "No Vitals")

    def test_doctor_can_add_note_and_is_directed_to_notes_tab(self):
        appointment = self.create_appointment(
            doctor_name=f"Dr. {self.user.get_full_name()}",
        )
        VitalSign.objects.create(
            appointment=appointment,
            temperature=36.75,
            blood_pressure="120/80",
            pulse_rate=72,
            oxygen=98,
        )
        self.client.force_login(self.user)
        notes_url = (
            f"{reverse('doctor-dashboard')}?section=records"
            f"&record={appointment.pk}&tab=notes"
        )

        response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "records", "record": appointment.pk, "tab": "history"},
        )
        self.assertContains(
            response,
            f'href="?section=records&amp;record={appointment.pk}&amp;tab=notes"',
        )

        response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "records", "record": appointment.pk, "tab": "notes"},
        )
        self.assertContains(response, "Add a patient note")
        self.assertContains(response, 'name="action" value="add_note"')

        response = self.client.post(
            notes_url,
            {"action": "add_note", "text": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["record_tab"], "notes")
        self.assertTrue(response.context["note_form"].errors)

        response = self.client.post(
            notes_url,
            {"action": "add_note", "text": "Follow-up next week."},
        )

        self.assertRedirects(response, notes_url)
        note = PatientNote.objects.get(appointment=appointment)
        self.assertIsNone(note.author)
        self.assertEqual(note.doctor_author, self.doctor)
        self.assertEqual(note.text, "Follow-up next week.")

        response = self.client.get(notes_url)
        self.assertContains(response, "Follow-up next week.")
        self.assertContains(response, "Morgan Lee")

    def test_doctor_cannot_add_note_to_an_unassigned_patient_record(self):
        appointment = self.create_appointment(doctor_name="Dr. Other Doctor")
        VitalSign.objects.create(
            appointment=appointment,
            temperature=36.75,
            blood_pressure="120/80",
            pulse_rate=72,
            oxygen=98,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            f"{reverse('doctor-dashboard')}?section=records&record={appointment.pk}&tab=notes",
            {"action": "add_note", "text": "Unauthorized note."},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(PatientNote.objects.filter(appointment=appointment).exists())

    def test_patient_history_is_scoped_to_selected_person(self):
        patient_account = get_user_model().objects.create_user(
            username="family.account",
            email="family@example.com",
            password="FamilyPass!9284",
            role="PATIENT",
        )
        selected = self.create_appointment(
            user=patient_account,
            doctor_name=f"Dr. {self.user.get_full_name()}",
            first_name="Taylor",
            last_name="Patient",
            birthdate=date(1990, 1, 1),
            appointment_date=timezone.localdate(),
        )
        VitalSign.objects.create(
            appointment=selected,
            temperature=36.75,
            blood_pressure="120/80",
            pulse_rate=72,
            oxygen=98,
        )
        self.create_appointment(
            user=patient_account,
            doctor_name=f"Dr. {self.user.get_full_name()}",
            first_name="Jamie",
            last_name="Patient",
            birthdate=date(1992, 2, 2),
            appointment_date=timezone.localdate() + timedelta(days=1),
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "records", "record": selected.pk, "tab": "history"},
        )

        history = list(response.context["selected_history"])
        self.assertEqual(history, [selected])

    def test_doctor_can_accept_matching_pending_request(self):
        appointment = self.create_appointment()
        self.client.force_login(self.user)

        queue_response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "queue"},
        )
        self.assertContains(queue_response, "Taylor Patient")

        response = self.client.post(
            reverse("doctor-accept-appointment", args=[appointment.pk])
        )

        self.assertRedirects(
            response,
            f"{reverse('doctor-dashboard')}?section=appointments&view=today",
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.ACCEPTED)
        self.assertEqual(appointment.doctor_name, "Dr. Morgan Lee")

        appointments_response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "appointments"},
        )
        self.assertContains(appointments_response, "Taylor Patient")

    def test_selected_doctor_request_waits_for_approval_before_schedule(self):
        appointment = self.create_appointment(
            doctor=self.doctor,
            doctor_name=str(self.doctor),
            appointment_date=timezone.localdate() + timedelta(days=1),
        )
        other_user = get_user_model().objects.create_user(
            username="another.doctor",
            role="DOCTOR",
        )
        Doctor.objects.create(
            user=other_user,
            hospital=self.hospital,
            specialization=self.doctor.specialization,
            license_number="LIC-002",
        )
        self.client.force_login(other_user)

        other_doctor_queue = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "queue"},
        )
        self.assertNotContains(other_doctor_queue, "Taylor Patient")
        self.assertEqual(
            self.client.post(
                reverse("doctor-accept-appointment", args=[appointment.pk])
            ).status_code,
            404,
        )

        self.client.force_login(self.user)

        queue_response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "queue"},
        )
        self.assertContains(queue_response, "Taylor Patient")
        self.assertContains(queue_response, "Awaiting review")

        appointments_response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "appointments", "view": "upcoming"},
        )
        self.assertNotContains(appointments_response, "Taylor Patient")

        response = self.client.post(
            reverse("doctor-accept-appointment", args=[appointment.pk])
        )
        self.assertRedirects(
            response,
            f"{reverse('doctor-dashboard')}?section=appointments&view=upcoming",
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.ACCEPTED)
        self.assertEqual(appointment.doctor, self.doctor)

        appointments_response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "appointments", "view": "upcoming"},
        )
        self.assertContains(appointments_response, "Taylor Patient")

    def test_vitals_completed_patient_moves_to_doctor_queue(self):
        appointment = self.create_appointment(
            doctor=self.doctor,
            doctor_name="Dr. Morgan Lee",
            status=Appointment.Status.CONFIRMED,
            arrival_time=timezone.now(),
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "queue"},
        )

        self.assertContains(response, "Taylor Patient")

    def test_doctor_appointment_details_show_latest_vitals(self):
        appointment = self.create_appointment(
            doctor=self.doctor,
            doctor_name="Dr. Morgan Lee",
            status=Appointment.Status.ACCEPTED,
        )
        VitalSign.objects.create(
            appointment=appointment,
            temperature="36.50",
            blood_pressure="120/80",
            pulse_rate=70,
            oxygen=98,
        )
        VitalSign.objects.create(
            appointment=appointment,
            temperature="37.25",
            blood_pressure="118/78",
            pulse_rate=72,
            oxygen=99,
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "appointments"},
        )

        self.assertContains(
            response,
            reverse("doctor-appointment-detail", args=[appointment.pk]),
        )
        self.assertContains(response, "data-appointment-open")
        self.assertNotContains(response, "<details class=\"row-details\">")

        detail_response = self.client.get(
            reverse("doctor-appointment-detail", args=[appointment.pk]),
            {"view": "today"},
        )
        self.assertContains(detail_response, "Patient information")
        self.assertContains(detail_response, "Appointment status and assignment")
        self.assertContains(detail_response, "doctors/css/appointment_detail.css")
        self.assertContains(
            detail_response,
            reverse("doctor-appointment-valid-id", args=[appointment.pk]),
        )
        self.assertContains(detail_response, 'class="uploaded-id-preview-card"')
        self.assertContains(detail_response, "Preview of uploaded ID for Taylor Patient")
        self.assertContains(detail_response, 'name="appointment_time"')
        self.assertContains(detail_response, "Latest vitals")
        self.assertContains(detail_response, "37.25")
        self.assertContains(detail_response, "118/78")

    def test_doctor_appointment_modal_loads_detail_fragment(self):
        appointment = self.create_appointment(
            doctor=self.doctor,
            doctor_name="Dr. Morgan Lee",
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("doctor-appointment-detail", args=[appointment.pk]),
            {"view": "today", "partial": "1"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "<!doctype html>")
        self.assertContains(response, "Patient information")
        self.assertContains(response, "Appointment status and assignment")

    def test_doctor_can_update_appointment_from_modal(self):
        appointment = self.create_appointment(
            doctor=self.doctor,
            doctor_name="Dr. Morgan Lee",
            appointment_time=time(9, 0),
        )
        self.client.force_login(self.user)

        response = self.client.post(
            f"{reverse('doctor-appointment-detail', args=[appointment.pk])}?view=today&partial=1",
            {
                "status": Appointment.Status.CONFIRMED,
                "appointment_time": "14:30",
                "view": "today",
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Appointment updated.")
        self.assertContains(response, 'data-status="confirmed"')
        self.assertContains(response, 'data-status-display="Confirmed"')
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.CONFIRMED)
        self.assertEqual(appointment.appointment_time, time(14, 30))

    def test_doctor_can_open_assigned_uploaded_id_inline(self):
        self.client.force_login(self.user)
        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                appointment = self.create_appointment(
                    doctor=self.doctor,
                    doctor_name="Dr. Morgan Lee",
                    valid_id=SimpleUploadedFile(
                        "patient-id.png",
                        b"test-image-content",
                        content_type="image/png",
                    ),
                )

                response = self.client.get(
                    reverse("doctor-appointment-valid-id", args=[appointment.pk])
                )

                self.assertEqual(response.status_code, 200)
                self.assertIn("inline", response["Content-Disposition"])
                self.assertEqual(b"".join(response.streaming_content), b"test-image-content")

    def test_doctor_cannot_open_another_doctors_uploaded_id(self):
        appointment = self.create_appointment(doctor_name="Dr. Another Doctor")
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("doctor-appointment-valid-id", args=[appointment.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_doctor_can_update_status_of_assigned_appointment(self):
        appointment = self.create_appointment(
            appointment_date=timezone.localdate() + timedelta(days=1),
            doctor=self.doctor,
            doctor_name="Dr. Morgan Lee",
            status=Appointment.Status.CONFIRMED,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("doctor-appointment-detail", args=[appointment.pk]),
            {
                "status": Appointment.Status.ARRIVED,
                "appointment_time": "14:30",
                "view": "upcoming",
            },
        )

        self.assertRedirects(
            response,
            f"{reverse('doctor-appointment-detail', args=[appointment.pk])}?view=upcoming",
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.ARRIVED)
        self.assertEqual(appointment.appointment_time, time(14, 30))

    def test_doctor_cannot_update_another_doctors_appointment(self):
        appointment = self.create_appointment(
            doctor_name="Dr. Another Doctor",
            status=Appointment.Status.CONFIRMED,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("doctor-appointment-detail", args=[appointment.pk]),
            {"status": Appointment.Status.CANCELLED},
        )

        self.assertEqual(response.status_code, 404)
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.Status.CONFIRMED)

    def test_specialty_requests_are_broadcast_across_hospitals_until_approved(self):
        self.create_appointment(hospital_name="")
        self.create_appointment(specialization="Neurology")
        cross_hospital_request = self.create_appointment(
            hospital_name="Other Hospital",
            first_name="Cross",
        )
        other_hospital = Hospital.objects.create(
            name="Other Hospital",
            address="Second Street",
            phone="987654321",
        )
        other_user = get_user_model().objects.create_user(
            username="cardiology.other",
            role="DOCTOR",
        )
        Doctor.objects.create(
            user=other_user,
            hospital=other_hospital,
            specialization=self.doctor.specialization,
            license_number="LIC-003",
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "queue"},
        )

        self.assertContains(response, "Taylor Patient")
        self.assertContains(response, "Cross Patient")
        self.assertEqual(response.context["queue"].count(), 2)

        self.client.post(
            reverse("doctor-accept-appointment", args=[cross_hospital_request.pk])
        )
        cross_hospital_request.refresh_from_db()
        self.assertEqual(cross_hospital_request.doctor, self.doctor)

        self.client.force_login(other_user)
        other_doctor_queue = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "queue"},
        )
        queued_appointment_ids = [
            queued_appointment.pk
            for queued_appointment in other_doctor_queue.context["queue"]
        ]
        self.assertNotIn(cross_hospital_request.pk, queued_appointment_ids)
        self.assertEqual(
            self.client.post(
                reverse("doctor-accept-appointment", args=[cross_hospital_request.pk])
            ).status_code,
            404,
        )

    def test_doctor_can_save_weekly_availability(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("doctor-dashboard") + "?section=availability",
            {
                "availability-TOTAL_FORMS": "1",
                "availability-INITIAL_FORMS": "0",
                "availability-MIN_NUM_FORMS": "0",
                "availability-MAX_NUM_FORMS": "1000",
                "availability-0-day": "MONDAY",
                "availability-0-start_time": "09:00",
                "availability-0-end_time": "17:00",
                "availability-0-slots": "30",
            },
        )

        self.assertRedirects(
            response,
            f"{reverse('doctor-dashboard')}?section=availability",
        )
        availability = Availability.objects.get(doctor=self.doctor)
        self.assertEqual(availability.day, "MONDAY")
        self.assertEqual(availability.start_time, time(9, 0))
        self.assertEqual(availability.end_time, time(17, 0))
        self.assertEqual(availability.slots, 30)
        availability_response = self.client.get(
            reverse("doctor-dashboard"),
            {"section": "availability"},
        )
        self.assertContains(availability_response, "Slots (patients)")


class ScheduleAdminWorkspaceTests(TestCase):
    def setUp(self):
        admin_user = get_user_model().objects.create_superuser(
            username="schedule-admin",
            email="admin@example.com",
            password="secret123",
        )
        self.client.force_login(admin_user)
        self.hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        self.doctor_user = get_user_model().objects.create_user(
            username="morgan.lee",
            first_name="Morgan",
            last_name="Lee",
        )
        self.doctor = Doctor.objects.create(
            user=self.doctor_user,
            hospital=self.hospital,
            specialization="Cardiology",
            license_number="LIC-001",
        )

    def test_schedule_list_filters_in_custom_workspace(self):
        Availability.objects.create(
            doctor=self.doctor,
            day="MONDAY",
            start_time=time(9, 0),
            end_time=time(12, 0),
        )
        Availability.objects.create(
            doctor=self.doctor,
            day="TUESDAY",
            start_time=time(13, 0),
            end_time=time(17, 0),
        )

        response = self.client.get(
            reverse("admin-schedules"),
            {"q": "Morgan", "day": "MONDAY"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "hospital_admin/schedules.html")
        self.assertContains(response, "Monday")
        self.assertEqual(response.context["page_obj"].paginator.count, 1)
        self.assertEqual(response.context["page_obj"].object_list[0].day, "MONDAY")
        self.assertContains(response, "30 patients")
        self.assertNotContains(response, "30 min")
        self.assertNotContains(
            response,
            reverse("admin:doctors_availability_changelist"),
        )

    def test_schedule_can_be_added_edited_and_deleted(self):
        response = self.client.post(reverse("admin-schedule-add"), {
            "doctor": self.doctor.pk,
            "day": "MONDAY",
            "start_time": "09:00",
            "end_time": "17:00",
            "slots": "30",
        })

        self.assertRedirects(response, reverse("admin-schedules"))
        schedule = Availability.objects.get(doctor=self.doctor)
        response = self.client.post(
            reverse("admin-schedule-edit", args=[schedule.pk]),
            {
                "doctor": self.doctor.pk,
                "day": "TUESDAY",
                "start_time": "10:00",
                "end_time": "16:00",
                "slots": "20",
            },
        )

        self.assertRedirects(response, reverse("admin-schedules"))
        schedule.refresh_from_db()
        self.assertEqual(schedule.day, "TUESDAY")
        self.assertEqual(schedule.start_time, time(10, 0))
        self.assertEqual(schedule.end_time, time(16, 0))
        self.assertEqual(schedule.slots, 20)

        response = self.client.post(
            reverse("admin-schedule-delete", args=[schedule.pk]),
        )

        self.assertRedirects(response, reverse("admin-schedules"))
        self.assertFalse(Availability.objects.filter(pk=schedule.pk).exists())

    def test_schedule_form_rejects_end_time_before_start_time(self):
        response = self.client.post(reverse("admin-schedule-add"), {
            "doctor": self.doctor.pk,
            "day": "MONDAY",
            "start_time": "17:00",
            "end_time": "09:00",
            "slots": "30",
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "End time must be later than start time.")
        self.assertFalse(Availability.objects.exists())

    def test_schedule_form_rejects_zero_patient_slots(self):
        response = self.client.post(reverse("admin-schedule-add"), {
            "doctor": self.doctor.pk,
            "day": "MONDAY",
            "start_time": "09:00",
            "end_time": "17:00",
            "slots": "0",
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Availability.objects.exists())

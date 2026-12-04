from datetime import date
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse

from appointments.models import Appointment
from doctors.models import Doctor, Prescription
from hospitals.models import Hospital
from nurse.models import Nurse, PatientNote, VitalSign
from patients.models import Patient
from .models import MedicalFile


class FileAccessTests(TestCase):
    def create_patient(self, username):
        user = get_user_model().objects.create_user(username=username, password="test")
        return Patient.objects.create(
            user=user,
            birthdate=date(1990, 1, 1),
            gender="Prefer not to say",
            mobile="09123456789",
            address="Main Street",
            emergency_contact="Contact",
        )

    def test_files_page_opens_without_redirecting(self):
        response = self.client.get(reverse("files:list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "All Files")
        self.assertContains(
            response,
            "Prescriptions, vital signs, visit history, and uploaded files will appear here.",
        )

    def test_patient_files_page_renders(self):
        patient = self.create_patient("patient")
        self.client.force_login(patient.user)

        response = self.client.get(reverse("files:list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "/static/files/css/files.css")
        self.assertContains(response, 'class="files-sidebar"')
        self.assertNotContains(response, 'class="files-menu"')
        self.assertContains(response, "All Files")
        self.assertContains(response, "Prescription")
        self.assertContains(response, "Vital Signs")
        self.assertContains(response, "History")
        self.assertContains(response, "Lab Tests")
        self.assertContains(
            response,
            "Prescriptions, vital signs, visit history, and uploaded files will appear here.",
        )

    def test_patient_files_include_doctor_prescriptions_nurse_vitals_and_history(self):
        patient = self.create_patient("record-owner")
        hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        doctor_user = get_user_model().objects.create_user(
            username="record-doctor",
            first_name="Morgan",
            last_name="Lee",
        )
        doctor = Doctor.objects.create(
            user=doctor_user,
            hospital=hospital,
            specialization="Cardiology",
            license_number="LIC-001",
        )
        nurse_user = get_user_model().objects.create_user(
            username="record-nurse",
            first_name="Taylor",
            last_name="Nurse",
        )
        nurse = Nurse.objects.create(user=nurse_user, hospital=hospital)
        appointment = Appointment.objects.create(
            user=patient.user,
            doctor=doctor,
            doctor_name="Dr. Morgan Lee",
            hospital_name=hospital.name,
            specialization="Cardiology",
            appointment_date=date(2026, 12, 3),
            appointment_time="10:30",
            last_name="Patient",
            first_name="Alex",
            birthdate=date(1990, 1, 1),
            gender="Female",
            email="alex@example.com",
            contact_number="09123456789",
            region="NCR",
            province="Metro Manila",
            municipality="Manila",
            barangay="Barangay One",
            valid_id="",
            status=Appointment.Status.COMPLETED,
        )
        Prescription.objects.create(
            doctor=doctor,
            appointment=appointment,
            medications=[{
                "name": "Amoxicillin",
                "dosage": "500 mg",
                "frequency": "Twice daily",
                "duration": "7 days",
                "quantity": "14 capsules",
            }],
            instructions="Take after meals.",
            diagnosis="Infection",
            status=Prescription.Status.SENT,
        )
        VitalSign.objects.create(
            appointment=appointment,
            recorded_by=nurse,
            temperature="36.50",
            blood_pressure="120/80",
            pulse_rate=70,
            oxygen=98,
        )
        PatientNote.objects.create(
            appointment=appointment,
            author=nurse,
            text="Follow-up with the clinic.",
        )
        PatientNote.objects.create(
            appointment=appointment,
            doctor_author=doctor,
            text="Doctor follow-up note.",
        )
        MedicalFile.objects.create(
            patient=patient,
            file_type="LAB",
            document="medical_files/lab-result.pdf",
        )
        self.client.force_login(patient.user)

        all_records = self.client.get(reverse("files:list"))
        prescriptions = self.client.get(
            reverse("files:list"),
            {"type": "PRESCRIPTION"},
        )
        vitals = self.client.get(reverse("files:list"), {"type": "VITALS"})
        history = self.client.get(reverse("files:list"), {"type": "HISTORY"})
        lab_files = self.client.get(reverse("files:list"), {"type": "LAB"})

        self.assertContains(all_records, "Amoxicillin")
        self.assertContains(all_records, "120/80")
        self.assertContains(all_records, "Follow-up with the clinic.")
        self.assertContains(all_records, "Nurse note · Alex Patient")
        self.assertContains(all_records, "Doctor note · Alex Patient")
        self.assertContains(all_records, "Doctor follow-up note.")
        self.assertContains(all_records, "Cardiology appointment")
        self.assertContains(all_records, "lab-result.pdf")
        self.assertContains(all_records, '<details class="record-details">')
        self.assertContains(all_records, 'class="prescription-row"')
        self.assertContains(all_records, 'class="prescription-dialog"')
        for column in ("Medication", "Dosage", "Frequency", "Duration", "Quantity"):
            with self.subTest(prescription_column=column):
                self.assertContains(all_records, f">{column}</th>")
        self.assertContains(all_records, "Central Hospital")
        self.assertContains(all_records, "Print / Save as PDF")
        self.assertContains(all_records, "Open or download file")
        self.assertContains(prescriptions, "Amoxicillin")
        self.assertNotContains(prescriptions, "120/80")
        self.assertContains(vitals, "120/80")
        self.assertNotContains(vitals, "Follow-up with the clinic.")
        self.assertContains(history, "Follow-up with the clinic.")
        self.assertContains(history, "Cardiology appointment")
        self.assertNotContains(history, "Amoxicillin")
        self.assertContains(lab_files, "lab-result.pdf")
        self.assertNotContains(lab_files, "Amoxicillin")

    def test_lab_tests_category_uses_same_active_state_as_all_files(self):
        response = self.client.get(reverse("files:list"), {"type": "LAB"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f'href="{reverse("files:list")}?type=LAB" class="selected"',
        )
        self.assertContains(response, "lab-test-logo")

    def test_patient_cannot_download_another_patients_file(self):
        patient = self.create_patient("patient")
        other_patient = self.create_patient("other")
        medical_file = MedicalFile.objects.create(
            patient=other_patient,
            file_type="LAB",
            document="medical_files/private.pdf",
        )
        self.client.force_login(patient.user)

        response = self.client.get(reverse("files:download", args=[medical_file.pk]))

        self.assertEqual(response.status_code, 404)


class MedicalFileAdminWorkspaceTests(TestCase):
    def setUp(self):
        admin_user = get_user_model().objects.create_superuser(
            username="files-admin",
            email="admin@example.com",
            password="secret123",
        )
        self.client.force_login(admin_user)
        user = get_user_model().objects.create_user(
            username="medical-patient",
            first_name="Alex",
            last_name="Morgan",
            email="alex@example.com",
        )
        self.patient = Patient.objects.create(
            user=user,
            birthdate=date(1990, 1, 1),
            gender="Female",
            mobile="09123456789",
            address="Main Street",
            emergency_contact="Maria Doe",
        )

    def test_file_list_uses_custom_workspace(self):
        medical_file = MedicalFile.objects.create(
            patient=self.patient,
            file_type="LAB",
            document="medical_files/lab-result.pdf",
        )

        response = self.client.get(reverse("admin-files"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "hospital_admin/files.html")
        self.assertContains(response, "Alex Morgan")
        self.assertContains(response, reverse("admin-file-download", args=[medical_file.pk]))
        self.assertNotContains(response, reverse("admin:files_medicalfile_changelist"))

    def test_file_can_be_uploaded_and_downloaded_through_staff_route(self):
        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(reverse("admin-file-add"), {
                    "patient": self.patient.pk,
                    "file_type": "LAB",
                    "document": SimpleUploadedFile(
                        "lab-result.pdf",
                        b"private test document",
                        content_type="application/pdf",
                    ),
                })

                self.assertRedirects(response, reverse("admin-files"))
                medical_file = MedicalFile.objects.get(patient=self.patient)
                download = self.client.get(
                    reverse("admin-file-download", args=[medical_file.pk])
                )

                self.assertEqual(download.status_code, 200)
                self.assertEqual(
                    b"".join(download.streaming_content),
                    b"private test document",
                )
                download.close()

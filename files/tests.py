from datetime import date
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse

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
        self.assertContains(response, "Files from your doctors or lab tests will go here.")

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
        self.assertContains(response, "Lab Tests")
        self.assertContains(response, "lab-test-logo")
        self.assertContains(response, "Files from your doctors or lab tests will go here.")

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

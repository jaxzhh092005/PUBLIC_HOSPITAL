from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from patients.models import Patient


class PatientDashboardTests(TestCase):
    def test_patient_dashboard_requires_login(self):
        response = self.client.get(reverse('patients:dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(response, '/signin/?next=/patients/')

    def test_patient_dashboard_renders_for_logged_in_patient(self):
        user = get_user_model().objects.create_user(
            username='patient1',
            email='patient1@example.com',
            password='secret123',
        )
        Patient.objects.create(
            user=user,
            birthdate='1990-01-15',
            gender='Female',
            mobile='09123456789',
            address='123 Main Street',
            emergency_contact='Maria Doe',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('patients:dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Patient Dashboard')


class PatientAdminWorkspaceTests(TestCase):
    def setUp(self):
        admin_user = get_user_model().objects.create_superuser(
            username="patients-admin",
            email="admin@example.com",
            password="secret123",
        )
        self.client.force_login(admin_user)

    def test_patient_list_uses_custom_workspace_and_searches(self):
        user = get_user_model().objects.create_user(
            username="patient-one",
            first_name="Alex",
            last_name="Morgan",
            email="alex@example.com",
        )
        Patient.objects.create(
            user=user,
            birthdate="1990-01-15",
            gender="Female",
            mobile="09123456789",
            address="Main Street",
            emergency_contact="Maria Doe",
        )

        response = self.client.get(reverse("admin-patients"), {"q": "Alex"})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "hospital_admin/patients.html")
        self.assertContains(response, "Alex Morgan")
        self.assertNotContains(response, reverse("admin:patients_patient_changelist"))

    def test_patient_profile_can_be_created_and_updated(self):
        user = get_user_model().objects.create_user(
            username="new-patient",
            first_name="Jamie",
            last_name="Patient",
            email="jamie@example.com",
            role="PATIENT",
        )
        response = self.client.post(reverse("admin-patient-add"), {
            "user": user.pk,
            "birthdate": "1992-04-03",
            "gender": "Other",
            "mobile": "09123456789",
            "address": "1 Main Street",
            "emergency_contact": "Jordan Patient",
        })

        self.assertRedirects(response, reverse("admin-patients"))
        patient = Patient.objects.get(user=user)
        response = self.client.post(
            reverse("admin-patient-edit", args=[patient.pk]),
            {
                "birthdate": "1992-04-03",
                "gender": "Other",
                "mobile": "09999999999",
                "address": "2 Main Street",
                "emergency_contact": "Jordan Patient",
            },
        )

        self.assertRedirects(response, reverse("admin-patients"))
        patient.refresh_from_db()
        self.assertEqual(patient.mobile, "09999999999")
        self.assertEqual(patient.address, "2 Main Street")

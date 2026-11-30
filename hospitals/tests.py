from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Hospital


class HospitalAdminWorkspaceTests(TestCase):
    def setUp(self):
        admin_user = get_user_model().objects.create_superuser(
            username="hospital-admin",
            email="admin@example.com",
            password="secret123",
        )
        self.client.force_login(admin_user)

    def test_hospital_list_searches_in_custom_workspace(self):
        Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        Hospital.objects.create(
            name="West Clinic",
            address="West Avenue",
            phone="987654321",
        )

        response = self.client.get(reverse("admin-hospitals"), {"q": "Central"})

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "hospital_admin/hospitals.html")
        self.assertContains(response, "Central Hospital")
        self.assertNotContains(response, "West Clinic")
        self.assertNotContains(
            response,
            reverse("admin:hospitals_hospital_changelist"),
        )

    def test_hospital_can_be_created_and_updated_in_custom_workspace(self):
        response = self.client.post(reverse("admin-hospital-add"), {
            "name": "Central Hospital",
            "address": "Main Street",
            "phone": "123456789",
        })

        self.assertRedirects(response, reverse("admin-hospitals"))
        hospital = Hospital.objects.get(name="Central Hospital")
        response = self.client.post(
            reverse("admin-hospital-edit", args=[hospital.pk]),
            {
                "name": "Central Medical Center",
                "address": "Second Street",
                "phone": "555555555",
            },
        )

        self.assertRedirects(response, reverse("admin-hospitals"))
        hospital.refresh_from_db()
        self.assertEqual(hospital.name, "Central Medical Center")
        self.assertEqual(hospital.address, "Second Street")
        self.assertEqual(hospital.phone, "555555555")

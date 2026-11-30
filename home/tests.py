from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from doctors.models import Doctor
from hospitals.models import Hospital


class HomePageTests(TestCase):
    def test_home_page_renders(self):
        response = self.client.get(reverse("home:home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Schedule Your Appointment")
        self.assertContains(
            response,
            f'href="{reverse("landing")}" class="navbar-brand"',
        )
        self.assertContains(response, "/static/css/base.css")
        self.assertContains(response, "/static/home/css/home.css")
        self.assertContains(response, reverse("home:home"))
        self.assertContains(response, reverse("doctors:list"))
        self.assertContains(response, reverse("bookings:list"))
        self.assertContains(response, reverse("files:list"))

    def test_next_saves_appointment_type_and_opens_step_one(self):
        user = get_user_model().objects.create_user(username="patient")
        self.client.force_login(user)

        response = self.client.post(
            reverse("home:home"),
            {"appointment_type": "clinical"},
        )

        self.assertRedirects(response, reverse("appointments:step1"))
        self.assertEqual(self.client.session["appointment_type"], "clinical")

        step_response = self.client.get(response.url)
        self.assertEqual(step_response.status_code, 200)
        self.assertContains(step_response, "Specialization")
        self.assertContains(step_response, 'name="specialization"')
        self.assertContains(step_response, "appointments/css/appointments.css")
        self.assertContains(step_response, 'aria-label="Booking progress"')

    def test_next_preserves_selected_doctor_for_specialization_step(self):
        user = get_user_model().objects.create_user(username="doctor")
        hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        doctor = Doctor.objects.create(
            user=user,
            hospital=hospital,
            specialization="Cardiology",
            license_number="LIC-CARD",
        )
        home_response = self.client.get(
            reverse("home:home"),
            {"doctor": doctor.pk},
        )
        self.assertEqual(home_response.context["selected_doctor"], doctor)
        self.assertContains(
            home_response,
            f'<input type="hidden" name="doctor" value="{doctor.pk}">',
        )

        patient = get_user_model().objects.create_user(username="patient")
        self.client.force_login(patient)

        response = self.client.post(
            reverse("home:home"),
            {"appointment_type": "clinical", "doctor": doctor.pk},
        )

        self.assertRedirects(
            response,
            reverse("appointments:doctor", args=[doctor.pk]),
            fetch_redirect_response=False,
        )
        start_response = self.client.get(response.url)
        self.assertRedirects(
            start_response,
            reverse("appointments:step1"),
            fetch_redirect_response=False,
        )
        step_response = self.client.get(start_response.url)
        self.assertEqual(step_response.context["selected_doctor"], doctor)
        self.assertNotIn("form", step_response.context)

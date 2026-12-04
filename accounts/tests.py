from django.apps import apps
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from doctors.models import Doctor
from hospitals.models import Hospital

from .forms import MobileChangeForm
from .models import Profile
from nurse.models import Nurse


class AccountURLTests(TestCase):
    def test_account_edit_route_requires_authentication(self):
        response = self.client.get(reverse("accounts:edit"))
        login_url = f"{reverse('signin:login')}?next={reverse('accounts:edit')}"

        self.assertRedirects(
            response,
            login_url,
            fetch_redirect_response=False,
        )
        self.assertContains(self.client.get(login_url), f'name="next" value="{reverse("accounts:edit")}"')

    def test_settings_nav_link_targets_account_overview(self):
        response = self.client.get(reverse("home:home"))

        self.assertContains(response, f'href="{reverse("accounts:detail")}" class="nav-settings"')

    def test_account_edit_cancel_returns_to_previous_page(self):
        user_model = get_user_model()
        user = user_model.objects.create_user(
            username="user@example.com",
            email="user@example.com",
            password="secret123",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("accounts:edit"))

        self.assertContains(response, 'aria-label="Cancel" onclick="if (history.length > 1) { history.back(); return false; }"')

    def test_account_edit_save_returns_to_previous_page(self):
        user_model = get_user_model()
        user = user_model.objects.create_user(
            username="user@example.com",
            email="user@example.com",
            password="secret123",
        )
        self.client.force_login(user)
        previous_page = f"http://testserver{reverse('home:home')}"

        response = self.client.get(
            reverse("accounts:edit"),
            HTTP_REFERER=previous_page,
        )
        self.assertContains(response, f'name="next" value="{previous_page}"')

        response = self.client.post(reverse("accounts:edit"), {
            "first_name": "Updated",
            "middle_name": "",
            "last_name": "User",
            "birthdate": "",
            "next": previous_page,
        }, follow=True)

        self.assertRedirects(response, previous_page)
        self.assertContains(response, "Your account was updated.")
        self.assertContains(response, 'class="flash" role="status"')

    def test_account_edit_unchanged_data_does_not_show_success_message(self):
        user_model = get_user_model()
        user = user_model.objects.create_user(
            username="user@example.com",
            email="user@example.com",
            password="secret123",
            first_name="Same",
            last_name="User",
        )
        self.client.force_login(user)

        response = self.client.post(reverse("accounts:edit"), {
            "first_name": "Same",
            "middle_name": "",
            "last_name": "User",
            "birthdate": "",
            "next": reverse("accounts:detail"),
        }, follow=True)

        self.assertRedirects(response, reverse("accounts:detail"))
        self.assertNotContains(response, "Your account was updated.")
        self.assertNotContains(response, 'class="flash" role="status"')

    def test_account_edit_save_rejects_external_return_url(self):
        user_model = get_user_model()
        user = user_model.objects.create_user(
            username="user@example.com",
            email="user@example.com",
            password="secret123",
        )
        self.client.force_login(user)

        response = self.client.post(reverse("accounts:edit"), {
            "first_name": "Updated",
            "middle_name": "",
            "last_name": "User",
            "birthdate": "",
            "next": "https://example.com/",
        })

        self.assertRedirects(response, reverse("accounts:detail"))

    def test_signin_returns_to_account_settings(self):
        user_model = get_user_model()
        user_model.objects.create_user(
            username="user@example.com",
            email="user@example.com",
            password="secret123",
        )

        response = self.client.post(reverse("signin:login"), {
            "email": "user@example.com",
            "password": "secret123",
            "next": reverse("accounts:detail"),
            "remember": "on",
        })

        self.assertRedirects(response, reverse("accounts:detail"))
        self.assertContains(
            self.client.get(reverse("accounts:detail")),
            f'href="{reverse("accounts:edit")}" class="acc-icon" aria-label="Edit account"',
        )


class AdminAccessTests(TestCase):
    def test_doctor_create_form_uses_specialization_dropdown(self):
        admin_user = get_user_model().objects.create_superuser(
            username="admin@example.com",
            email="admin@example.com",
            password="secret123",
        )
        Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        self.client.force_login(admin_user)

        response = self.client.get(reverse("admin-doctor-add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<select name="specialization"')
        self.assertContains(response, '<option value="Cardiology">Cardiology</option>')
        self.assertContains(
            response,
            '<option value="OB-Gyn">Obstetrics &amp; Gynecology (OB-Gyn)</option>',
        )

    def test_superuser_can_manage_registered_project_models(self):
        admin_user = get_user_model().objects.create_superuser(
            username="admin@example.com",
            email="admin@example.com",
            password="secret123",
        )
        self.client.force_login(admin_user)

        for app_label in ("accounts", "appointments", "doctors", "files", "hospitals", "nurse", "patients"):
            for model in apps.get_app_config(app_label).get_models():
                with self.subTest(model=model.__name__):
                    self.assertTrue(admin.site.is_registered(model))
                    url = reverse(f"admin:{app_label}_{model._meta.model_name}_changelist")
                    self.assertEqual(self.client.get(url).status_code, 200)

    def test_admin_dashboard_uses_standalone_interface_and_links_to_workflows(self):
        admin_user = get_user_model().objects.create_superuser(
            username="admin@example.com",
            email="admin@example.com",
            password="secret123",
        )
        self.client.force_login(admin_user)

        response = self.client.get(reverse("admin-dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "hospital_admin/dashboard.html")
        self.assertContains(response, "CareBoard")
        self.assertContains(response, "Add doctor")
        self.assertContains(response, reverse("admin-doctor-add"))
        self.assertContains(response, reverse("admin-schedules"))
        self.assertContains(response, reverse("admin-appointments"))
        self.assertContains(response, reverse("admin-hospitals"))
        self.assertNotContains(response, f'href="{reverse("admin-users")}"')
        self.assertNotContains(response, f'href="{reverse("admin-patients")}"')
        self.assertNotContains(response, f'href="{reverse("admin-files")}"')

    def test_advanced_admin_uses_hospital_scheduling_workspace(self):
        admin_user = get_user_model().objects.create_superuser(
            username="admin@example.com",
            email="admin@example.com",
            password="secret123",
        )
        self.client.force_login(admin_user)

        response = self.client.get(reverse("admin-advanced"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "hospital_admin/advanced.html")
        self.assertContains(response, "Advanced admin")
        self.assertContains(response, reverse("admin-doctors"))
        self.assertNotContains(response, f'href="{reverse("admin-users")}"')
        self.assertNotContains(response, f'href="{reverse("admin-patients")}"')
        self.assertNotContains(response, f'href="{reverse("admin-files")}"')
        self.assertNotContains(response, reverse("admin:doctors_doctor_changelist"))

    def test_dashboard_doctor_form_creates_doctor_and_login(self):
        admin_user = get_user_model().objects.create_superuser(
            username="admin@example.com",
            email="admin@example.com",
            password="secret123",
        )
        hospital = Hospital.objects.create(
            name="Central Hospital",
            address="Main Street",
            phone="123456789",
        )
        self.client.force_login(admin_user)

        response = self.client.post(reverse("admin-doctor-add"), {
            "first_name": "Morgan",
            "last_name": "Lee",
            "username": "morgan.lee",
            "email": "morgan@example.com",
            "hospital": hospital.pk,
            "specialization": "Cardiology",
            "license_number": "LIC-001",
            "password": "Strong!Password492",
            "password_confirm": "Strong!Password492",
        })

        self.assertRedirects(response, reverse("admin-doctors"))
        doctor = Doctor.objects.get(user__username="morgan.lee")
        self.assertEqual(doctor.user.role, "DOCTOR")
        self.assertEqual(doctor.hospital, hospital)
        self.assertTrue(doctor.user.check_password("Strong!Password492"))
        self.assertTrue(Profile.objects.filter(user=doctor.user).exists())

    def test_admin_dashboard_hides_shortcuts_without_model_permissions(self):
        staff_user = get_user_model().objects.create_user(
            username="staff@example.com",
            email="staff@example.com",
            password="secret123",
            role="ADMIN",
            is_staff=True,
        )
        self.client.force_login(staff_user)

        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, reverse("admin-doctor-add"))
        self.assertNotContains(response, reverse("admin:appointments_appointment_changelist"))


class AccountWorkspaceTests(TestCase):
    def setUp(self):
        admin_user = get_user_model().objects.create_superuser(
            username="accounts-admin",
            email="admin@example.com",
            password="secret123",
        )
        self.client.force_login(admin_user)

    def test_account_list_filters_in_custom_workspace(self):
        user_model = get_user_model()
        user_model.objects.create_user(
            username="morgan",
            email="morgan@example.com",
            password="secret123",
            first_name="Morgan",
            role="DOCTOR",
            is_active=True,
        )
        user_model.objects.create_user(
            username="casey",
            email="casey@example.com",
            password="secret123",
            first_name="Casey",
            role="PATIENT",
            is_active=True,
        )

        response = self.client.get(reverse("admin-users"), {
            "q": "Morgan",
            "role": "DOCTOR",
            "active": "yes",
        })

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "hospital_admin/accounts.html")
        self.assertContains(response, "Morgan")
        self.assertNotContains(response, "Casey")
        self.assertNotContains(response, reverse("admin:accounts_user_changelist"))

    def test_nurses_workspace_link_filters_accounts_to_nurses(self):
        user_model = get_user_model()
        user_model.objects.create_user(
            username="workspace-nurse",
            first_name="Nora",
            last_name="Nurse",
            role="NURSE",
        )
        user_model.objects.create_user(
            username="workspace-doctor",
            first_name="Drew",
            last_name="Doctor",
            role="DOCTOR",
        )

        response = self.client.get(reverse("admin-users"), {"role": "NURSE"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/HospitalSchedulingAdmin/users/?role=NURSE"')
        self.assertContains(response, 'class="nav-link active"')
        self.assertContains(response, "Nora Nurse")
        self.assertNotContains(response, "Drew Doctor")

    def test_add_account_from_nurses_defaults_role_to_nurse(self):
        admin_user = get_user_model().objects.create_superuser(
            username="admin@example.com",
            email="admin@example.com",
            password="secret123",
        )
        self.client.force_login(admin_user)

        response = self.client.get(reverse("admin-users"), {"role": "NURSE"})
        self.assertContains(
            response,
            f'href="{reverse("admin-user-add")}?role=NURSE"',
        )

        response = self.client.get(reverse("admin-user-add"), {"role": "NURSE"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"]["role"].value(), "NURSE")

    def test_account_can_be_created_and_updated_in_custom_workspace(self):
        hospital = Hospital.objects.create(
            name="Nurse Hospital",
            address="Main Street",
            phone="123456789",
        )
        response = self.client.post(reverse("admin-user-add"), {
            "username": "new-nurse",
            "email": "nurse@example.com",
            "first_name": "Taylor",
            "last_name": "Nurse",
            "role": "NURSE",
            "hospital": hospital.pk,
            "is_staff": "on",
            "is_active": "on",
            "password": "Strong!Password492",
            "password_confirm": "Strong!Password492",
        })

        self.assertRedirects(response, reverse("admin-users"))
        user = get_user_model().objects.get(username="new-nurse")
        self.assertEqual(user.role, "NURSE")
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password("Strong!Password492"))
        self.assertTrue(Profile.objects.filter(user=user).exists())
        self.assertEqual(Nurse.objects.get(user=user).hospital, hospital)

        response = self.client.post(
            reverse("admin-user-edit", args=[user.pk]),
            {
                "username": "new-nurse",
                "email": "nurse@example.com",
                "first_name": "Taylor",
                "last_name": "Nurse",
                "role": "ADMIN",
                "is_staff": "",
                "is_active": "",
            },
        )

        self.assertRedirects(response, reverse("admin-users"))
        user.refresh_from_db()
        self.assertEqual(user.role, "ADMIN")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_active)

    def test_existing_nurse_account_can_be_linked_to_a_hospital(self):
        hospital = Hospital.objects.create(
            name="Nurse Hospital",
            address="Main Street",
            phone="123456789",
        )
        user = get_user_model().objects.create_user(
            username="unlinked-nurse",
            email="unlinked-nurse@example.com",
            role="NURSE",
        )

        response = self.client.post(
            reverse("admin-user-edit", args=[user.pk]),
            {
                "username": "unlinked-nurse",
                "email": "unlinked-nurse@example.com",
                "first_name": "",
                "last_name": "",
                "role": "NURSE",
                "hospital": hospital.pk,
                "is_staff": "",
                "is_active": "on",
            },
        )

        self.assertRedirects(response, reverse("admin-users"))
        self.assertEqual(Nurse.objects.get(user=user).hospital, hospital)
        self.client.force_login(user)
        check_in_response = self.client.get(reverse("nurse:check_in"))
        self.assertEqual(check_in_response.status_code, 200)

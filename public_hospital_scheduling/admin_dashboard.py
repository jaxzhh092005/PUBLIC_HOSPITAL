from pathlib import Path

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import permission_required
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.contrib.auth.password_validation import validate_password
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import Profile
from appointments.models import Appointment
from doctors.forms import AdminAvailabilityForm
from doctors.models import Availability, Doctor
from files.models import MedicalFile
from hospitals.models import Hospital
from nurse.models import Nurse
from patients.models import Patient


User = get_user_model()

DOCTOR_SPECIALIZATIONS = (
    ("General Medicine", "General Medicine"),
    ("Family Medicine", "Family Medicine"),
    ("Cardiology", "Cardiology"),
    ("Dermatology", "Dermatology"),
    ("Endocrinology", "Endocrinology"),
    ("ENT", "Ear, Nose & Throat (ENT)"),
    ("Gastroenterology", "Gastroenterology"),
    ("Nephrology", "Nephrology"),
    ("Neurology", "Neurology"),
    ("OB-Gyn", "Obstetrics & Gynecology (OB-Gyn)"),
    ("Ophthalmology", "Ophthalmology"),
    ("Orthopedic Surgery", "Orthopedic Surgery"),
    ("Pediatrics", "Pediatrics"),
    ("Pulmonology", "Pulmonology"),
    ("Urology", "Urology"),
)


class DoctorCreateForm(forms.Form):
    first_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "given-name"}))
    last_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "family-name"}))
    username = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "username"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    hospital = forms.ModelChoiceField(queryset=Hospital.objects.none())
    specialization = forms.ChoiceField(
        choices=(("", "Select a specialization"), *DOCTOR_SPECIALIZATIONS),
        widget=forms.Select(attrs={"autocomplete": "off"}),
    )
    license_number = forms.CharField(max_length=50)
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password_confirm = forms.CharField(
        label="Confirm password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["hospital"].queryset = Hospital.objects.order_by("name")

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        user_model = get_user_model()
        if user_model.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("An account with this username already exists.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        user_model = get_user_model()
        if user_model.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        password_confirm = cleaned_data.get("password_confirm")
        if password and password_confirm and password != password_confirm:
            self.add_error("password_confirm", "The passwords do not match.")

        if password and not self.has_error("password_confirm"):
            user_model = get_user_model()
            candidate = user_model(
                username=cleaned_data.get("username", ""),
                first_name=cleaned_data.get("first_name", ""),
                last_name=cleaned_data.get("last_name", ""),
                email=cleaned_data.get("email", ""),
            )
            try:
                validate_password(password, user=candidate)
            except ValidationError as error:
                self.add_error("password", error)
        return cleaned_data

    def save(self):
        if not self.is_valid():
            raise ValueError("DoctorCreateForm must be valid before saving.")

        user_model = get_user_model()
        with transaction.atomic():
            user = user_model.objects.create_user(
                username=self.cleaned_data["username"],
                email=self.cleaned_data["email"],
                password=self.cleaned_data["password"],
                first_name=self.cleaned_data["first_name"],
                last_name=self.cleaned_data["last_name"],
                role="DOCTOR",
            )
            Profile.objects.create(user=user)
            return Doctor.objects.create(
                user=user,
                hospital=self.cleaned_data["hospital"],
                specialization=self.cleaned_data["specialization"],
                license_number=self.cleaned_data["license_number"],
            )


class AppointmentFilterForm(forms.Form):
    q = forms.CharField(required=False, label="Search")
    status = forms.ChoiceField(
        required=False,
        choices=(("", "All statuses"), *Appointment.Status.choices),
    )
    specialization = forms.ChoiceField(required=False, label="Specialty")
    start_date = forms.DateField(
        required=False,
        label="From",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    end_date = forms.DateField(
        required=False,
        label="To",
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        specializations = Appointment.objects.order_by().values_list(
            "specialization", flat=True
        ).distinct()
        self.fields["specialization"].choices = (
            ("", "All specialties"),
            *((value, value) for value in specializations),
        )

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        if start_date and end_date and end_date < start_date:
            self.add_error("end_date", "The end date must be on or after the start date.")
        return cleaned_data


class AppointmentUpdateForm(forms.Form):
    status = forms.ChoiceField(choices=Appointment.Status.choices)
    appointment_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(attrs={"type": "time"}),
    )
    doctor_name = forms.CharField(max_length=120, required=False)
    hospital_name = forms.CharField(max_length=150, required=False)


class HospitalForm(forms.ModelForm):
    class Meta:
        model = Hospital
        fields = ("name", "address", "phone")


class AvailabilityFilterForm(forms.Form):
    q = forms.CharField(required=False, label="Search")
    day = forms.ChoiceField(
        required=False,
        choices=(("", "All days"), *Availability.DAYS),
    )


class AccountFilterForm(forms.Form):
    q = forms.CharField(required=False, label="Search")
    role = forms.ChoiceField(
        required=False,
        choices=(("", "All roles"), *User.ROLE_CHOICES),
    )
    active = forms.ChoiceField(
        required=False,
        choices=(("", "All accounts"), ("yes", "Active"), ("no", "Inactive")),
    )


class AccountCreateForm(forms.Form):
    username = forms.CharField(max_length=150)
    email = forms.EmailField(required=False)
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    role = forms.ChoiceField(choices=User.ROLE_CHOICES)
    hospital = forms.ModelChoiceField(
        queryset=Hospital.objects.none(),
        required=False,
        label="Hospital (required for nurses)",
    )
    is_staff = forms.BooleanField(required=False, label="Staff access")
    is_active = forms.BooleanField(required=False, initial=True, label="Active account")
    password = forms.CharField(widget=forms.PasswordInput)
    password_confirm = forms.CharField(
        label="Confirm password",
        widget=forms.PasswordInput,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["hospital"].queryset = Hospital.objects.order_by("name")

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("An account with this username already exists.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if email and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("role") == "NURSE" and not cleaned_data.get("hospital"):
            self.add_error("hospital", "Select the hospital this nurse belongs to.")
        password = cleaned_data.get("password")
        password_confirm = cleaned_data.get("password_confirm")
        if password and password_confirm and password != password_confirm:
            self.add_error("password_confirm", "The passwords do not match.")
        if password and not self.has_error("password_confirm"):
            candidate = User(
                username=cleaned_data.get("username", ""),
                first_name=cleaned_data.get("first_name", ""),
                last_name=cleaned_data.get("last_name", ""),
                email=cleaned_data.get("email", ""),
            )
            try:
                validate_password(password, user=candidate)
            except ValidationError as error:
                self.add_error("password", error)
        return cleaned_data

    def save(self):
        if not self.is_valid():
            raise ValueError("AccountCreateForm must be valid before saving.")
        user = User.objects.create_user(
            username=self.cleaned_data["username"],
            email=self.cleaned_data["email"],
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
            role=self.cleaned_data["role"],
            is_staff=self.cleaned_data["is_staff"],
            is_active=self.cleaned_data["is_active"],
            password=self.cleaned_data["password"],
        )
        Profile.objects.get_or_create(user=user)
        if user.role == "NURSE":
            Nurse.objects.create(user=user, hospital=self.cleaned_data["hospital"])
        return user


class AccountUpdateForm(forms.ModelForm):
    hospital = forms.ModelChoiceField(
        queryset=Hospital.objects.none(),
        required=False,
        label="Hospital (required for nurses)",
    )

    class Meta:
        model = User
        fields = (
            "username",
            "email",
            "first_name",
            "last_name",
            "role",
            "is_staff",
            "is_active",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["hospital"].queryset = Hospital.objects.order_by("name")
        nurse = Nurse.objects.filter(user=self.instance).first()
        if nurse:
            self.initial["hospital"] = nurse.hospital_id

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("role") == "NURSE" and not cleaned_data.get("hospital"):
            self.add_error("hospital", "Select the hospital this nurse belongs to.")
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit and user.role == "NURSE":
            Nurse.objects.update_or_create(
                user=user,
                defaults={"hospital": self.cleaned_data["hospital"]},
            )
        return user

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        duplicates = User.objects.filter(username__iexact=username).exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError("An account with this username already exists.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        duplicates = User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if email and duplicates.exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class PatientCreateForm(forms.ModelForm):
    user = forms.ModelChoiceField(
        queryset=User.objects.none(),
        label="Patient account",
    )

    class Meta:
        model = Patient
        fields = ("user", "birthdate", "gender", "mobile", "address", "emergency_contact")
        widgets = {
            "birthdate": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = User.objects.filter(
            role="PATIENT",
            patient__isnull=True,
        ).order_by("last_name", "first_name", "username")


class PatientUpdateForm(forms.ModelForm):
    class Meta:
        model = Patient
        fields = ("birthdate", "gender", "mobile", "address", "emergency_contact")
        widgets = {
            "birthdate": forms.DateInput(attrs={"type": "date"}),
        }


class MedicalFileFilterForm(forms.Form):
    q = forms.CharField(required=False, label="Search")
    file_type = forms.ChoiceField(
        required=False,
        choices=(("", "All file types"), *MedicalFile.FILE_TYPES),
        label="File type",
    )


class MedicalFileForm(forms.ModelForm):
    class Meta:
        model = MedicalFile
        fields = ("patient", "file_type", "document")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["patient"].queryset = Patient.objects.select_related(
            "user"
        ).order_by("user__last_name", "user__first_name", "user__username")


@staff_member_required
def dashboard(request):
    stats = []
    if request.user.has_perm("doctors.view_doctor"):
        stats.append({"label": "Doctors", "value": Doctor.objects.count(), "icon": "DR"})
    if request.user.has_perm("appointments.view_appointment"):
        stats.append({
            "label": "Pending appointments",
            "value": Appointment.objects.filter(status=Appointment.Status.PENDING).count(),
            "icon": "AP",
        })
    if request.user.has_perm("hospitals.view_hospital"):
        stats.append({"label": "Hospitals", "value": Hospital.objects.count(), "icon": "H"})
    if request.user.has_perm("accounts.view_user"):
        stats.append({"label": "Accounts", "value": get_user_model().objects.count(), "icon": "AC"})

    recent_appointments = []
    if request.user.has_perm("appointments.view_appointment"):
        recent_appointments = Appointment.objects.order_by("-created_at")[:6]

    return render(request, "hospital_admin/dashboard.html", {
        "stats": stats,
        "recent_appointments": recent_appointments,
    })


@staff_member_required
@permission_required("hospitals.view_hospital", raise_exception=True)
def hospital_list(request):
    search = request.GET.get("q", "").strip()
    hospitals = Hospital.objects.annotate(doctor_count=Count("doctors"))
    if search:
        hospitals = hospitals.filter(
            Q(name__icontains=search)
            | Q(address__icontains=search)
            | Q(phone__icontains=search)
        )
    page_obj = Paginator(hospitals.order_by("name"), 12).get_page(request.GET.get("page"))
    return render(request, "hospital_admin/hospitals.html", {
        "page_obj": page_obj,
        "search": search,
    })


def _hospital_form(request, hospital=None):
    form = HospitalForm(request.POST or None, instance=hospital)
    if request.method == "POST" and form.is_valid():
        saved_hospital = form.save()
        messages.success(request, f"{saved_hospital.name} was saved.")
        return redirect("admin-hospitals")
    return render(request, "hospital_admin/resource_form.html", {
        "form": form,
        "page_title": "Edit hospital" if hospital else "Add hospital",
        "section_label": "FACILITIES / HOSPITAL PROFILE",
        "page_description": "Update facility details used for doctor and appointment assignments.",
        "form_heading": "Hospital details",
        "form_description": "Enter the hospital name, address, and contact number.",
        "back_url": "admin-hospitals",
        "submit_label": "Save hospital",
    })


@staff_member_required
@permission_required("hospitals.add_hospital", raise_exception=True)
def hospital_create(request):
    return _hospital_form(request)


@staff_member_required
@permission_required("hospitals.change_hospital", raise_exception=True)
def hospital_edit(request, hospital_id):
    hospital = get_object_or_404(Hospital, pk=hospital_id)
    return _hospital_form(request, hospital)


@staff_member_required
@permission_required("doctors.view_availability", raise_exception=True)
def schedule_list(request):
    filter_form = AvailabilityFilterForm(request.GET if request.GET else None)
    schedules = Availability.objects.select_related(
        "doctor__user", "doctor__hospital"
    )
    if filter_form.is_valid():
        search = filter_form.cleaned_data["q"]
        day = filter_form.cleaned_data["day"]
        if search:
            schedules = schedules.filter(
                Q(doctor__user__first_name__icontains=search)
                | Q(doctor__user__last_name__icontains=search)
                | Q(doctor__user__username__icontains=search)
                | Q(doctor__specialization__icontains=search)
                | Q(doctor__hospital__name__icontains=search)
            )
        if day:
            schedules = schedules.filter(day=day)
    page_obj = Paginator(
        schedules.order_by("doctor__user__last_name", "doctor__user__first_name", "day", "start_time"),
        12,
    ).get_page(request.GET.get("page"))
    return render(request, "hospital_admin/schedules.html", {
        "filter_form": filter_form,
        "page_obj": page_obj,
    })


def _schedule_form(request, schedule=None):
    form = AdminAvailabilityForm(request.POST or None, instance=schedule)
    if request.method == "POST" and form.is_valid():
        saved_schedule = form.save()
        messages.success(request, f"{saved_schedule} was saved.")
        return redirect("admin-schedules")
    return render(request, "hospital_admin/resource_form.html", {
        "form": form,
        "page_title": "Edit schedule" if schedule else "Add schedule",
        "section_label": "DOCTOR AVAILABILITY / WEEKLY SCHEDULE",
        "page_description": "Set the days and hours when a doctor is available for appointments.",
        "form_heading": "Availability details",
        "form_description": "Choose a doctor, day, time range, and how many patients can be seen.",
        "back_url": "admin-schedules",
        "submit_label": "Save schedule",
    })


@staff_member_required
@permission_required("doctors.add_availability", raise_exception=True)
def schedule_create(request):
    return _schedule_form(request)


@staff_member_required
@permission_required("doctors.change_availability", raise_exception=True)
def schedule_edit(request, schedule_id):
    schedule = get_object_or_404(
        Availability.objects.select_related("doctor__user", "doctor__hospital"),
        pk=schedule_id,
    )
    return _schedule_form(request, schedule)


@staff_member_required
@permission_required("doctors.delete_availability", raise_exception=True)
@require_POST
def schedule_delete(request, schedule_id):
    schedule = get_object_or_404(Availability, pk=schedule_id)
    schedule.delete()
    messages.success(request, "Schedule deleted.")
    return redirect("admin-schedules")


@staff_member_required
@permission_required("accounts.view_user", raise_exception=True)
def account_list(request):
    filter_form = AccountFilterForm(request.GET if request.GET else None)
    users = User.objects.all()
    if filter_form.is_valid():
        filters = filter_form.cleaned_data
        if filters["q"]:
            users = users.filter(
                Q(username__icontains=filters["q"])
                | Q(first_name__icontains=filters["q"])
                | Q(last_name__icontains=filters["q"])
                | Q(email__icontains=filters["q"])
            )
        if filters["role"]:
            users = users.filter(role=filters["role"])
        if filters["active"] == "yes":
            users = users.filter(is_active=True)
        elif filters["active"] == "no":
            users = users.filter(is_active=False)
    page_obj = Paginator(users.order_by("last_name", "first_name", "username"), 12).get_page(
        request.GET.get("page")
    )
    return render(request, "hospital_admin/accounts.html", {
        "filter_form": filter_form,
        "page_obj": page_obj,
    })


@staff_member_required
@permission_required("accounts.add_user", raise_exception=True)
def account_create(request):
    form = AccountCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(request, f"Account for {user.get_full_name() or user.username} was created.")
        return redirect("admin-users")
    return render(request, "hospital_admin/resource_form.html", {
        "form": form,
        "page_title": "Add user account",
        "section_label": "SYSTEM TOOLS / USER ACCOUNTS",
        "page_description": "Create a user account and choose its role and access level.",
        "form_heading": "Account details",
        "form_description": "Set the user's identity, role, access, and initial password.",
        "back_url": "admin-users",
        "submit_label": "Create account",
    })


@staff_member_required
@permission_required("accounts.change_user", raise_exception=True)
def account_edit(request, user_id):
    user = get_object_or_404(User, pk=user_id)
    form = AccountUpdateForm(request.POST or None, instance=user)
    if request.method == "POST" and form.is_valid():
        saved_user = form.save()
        messages.success(request, f"Account for {saved_user.get_full_name() or saved_user.username} was updated.")
        return redirect("admin-users")
    return render(request, "hospital_admin/resource_form.html", {
        "form": form,
        "page_title": "Edit user account",
        "section_label": "SYSTEM TOOLS / USER ACCOUNTS",
        "page_description": "Update this account's identity, role, and access settings.",
        "form_heading": "Account details",
        "form_description": "Passwords and superuser access are not changed on this page.",
        "back_url": "admin-users",
        "submit_label": "Save account",
    })


@staff_member_required
@permission_required("patients.view_patient", raise_exception=True)
def patient_list(request):
    search = request.GET.get("q", "").strip()
    patients = Patient.objects.select_related("user")
    if search:
        patients = patients.filter(
            Q(user__username__icontains=search)
            | Q(user__first_name__icontains=search)
            | Q(user__last_name__icontains=search)
            | Q(user__email__icontains=search)
            | Q(mobile__icontains=search)
            | Q(emergency_contact__icontains=search)
        )
    page_obj = Paginator(
        patients.order_by("user__last_name", "user__first_name", "user__username"),
        12,
    ).get_page(request.GET.get("page"))
    return render(request, "hospital_admin/patients.html", {
        "page_obj": page_obj,
        "search": search,
    })


def _patient_form(request, patient=None):
    form_class = PatientUpdateForm if patient else PatientCreateForm
    form = form_class(request.POST or None, instance=patient) if patient else form_class(
        request.POST or None
    )
    if request.method == "POST" and form.is_valid():
        saved_patient = form.save()
        messages.success(request, f"Patient profile for {saved_patient.user} was saved.")
        return redirect("admin-patients")
    return render(request, "hospital_admin/resource_form.html", {
        "form": form,
        "page_title": "Edit patient" if patient else "Add patient",
        "section_label": "PATIENT SERVICES / PATIENT PROFILE",
        "page_description": "Manage the patient profile and emergency contact information.",
        "form_heading": "Patient details",
        "form_description": "Keep the patient information and contact details up to date.",
        "back_url": "admin-patients",
        "submit_label": "Save patient",
    })


@staff_member_required
@permission_required("patients.add_patient", raise_exception=True)
def patient_create(request):
    return _patient_form(request)


@staff_member_required
@permission_required("patients.change_patient", raise_exception=True)
def patient_edit(request, patient_id):
    patient = get_object_or_404(Patient.objects.select_related("user"), pk=patient_id)
    return _patient_form(request, patient)


@staff_member_required
@permission_required("files.view_medicalfile", raise_exception=True)
def medical_file_list(request):
    filter_form = MedicalFileFilterForm(request.GET if request.GET else None)
    files = MedicalFile.objects.select_related("patient__user")
    if filter_form.is_valid():
        search = filter_form.cleaned_data["q"]
        file_type = filter_form.cleaned_data["file_type"]
        if search:
            files = files.filter(
                Q(patient__user__username__icontains=search)
                | Q(patient__user__first_name__icontains=search)
                | Q(patient__user__last_name__icontains=search)
                | Q(patient__user__email__icontains=search)
                | Q(document__icontains=search)
            )
        if file_type:
            files = files.filter(file_type=file_type)
    page_obj = Paginator(files.order_by("-uploaded_at"), 12).get_page(
        request.GET.get("page")
    )
    return render(request, "hospital_admin/files.html", {
        "filter_form": filter_form,
        "page_obj": page_obj,
    })


def _medical_file_form(request, medical_file=None):
    form = MedicalFileForm(
        request.POST or None,
        request.FILES or None,
        instance=medical_file,
    )
    if request.method == "POST" and form.is_valid():
        saved_file = form.save()
        messages.success(request, f"{saved_file.get_file_type_display()} was saved.")
        return redirect("admin-files")
    return render(request, "hospital_admin/resource_form.html", {
        "form": form,
        "page_title": "Edit medical file" if medical_file else "Add medical file",
        "section_label": "SYSTEM TOOLS / FILES",
        "page_description": "Upload or update a file associated with a patient.",
        "form_heading": "Medical file details",
        "form_description": "Choose the patient and file type, then select the document.",
        "back_url": "admin-files",
        "submit_label": "Save file",
        "form_enctype": "multipart/form-data",
    })


@staff_member_required
@permission_required("files.add_medicalfile", raise_exception=True)
def medical_file_create(request):
    return _medical_file_form(request)


@staff_member_required
@permission_required("files.change_medicalfile", raise_exception=True)
def medical_file_edit(request, file_id):
    medical_file = get_object_or_404(
        MedicalFile.objects.select_related("patient__user"),
        pk=file_id,
    )
    return _medical_file_form(request, medical_file)


@staff_member_required
@permission_required("files.view_medicalfile", raise_exception=True)
def medical_file_download(request, file_id):
    medical_file = get_object_or_404(MedicalFile, pk=file_id)
    file_handle = default_storage.open(medical_file.document.name, "rb")
    return FileResponse(
        file_handle,
        as_attachment=True,
        filename=Path(medical_file.document.name).name,
    )


@staff_member_required
@permission_required("appointments.view_appointment", raise_exception=True)
def appointment_list(request):
    filter_form = AppointmentFilterForm(
        request.GET if request.GET else None,
    )
    appointments = Appointment.objects.all()
    if filter_form.is_valid():
        filters = filter_form.cleaned_data
        search = filters["q"]
        if search:
            appointments = appointments.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(email__icontains=search)
                | Q(contact_number__icontains=search)
                | Q(specialization__icontains=search)
            )
        if filters["status"]:
            appointments = appointments.filter(status=filters["status"])
        if filters["specialization"]:
            appointments = appointments.filter(specialization=filters["specialization"])
        if filters["start_date"]:
            appointments = appointments.filter(appointment_date__gte=filters["start_date"])
        if filters["end_date"]:
            appointments = appointments.filter(appointment_date__lte=filters["end_date"])

    page_obj = Paginator(appointments.order_by("-created_at"), 12).get_page(
        request.GET.get("page")
    )
    return render(request, "hospital_admin/appointments.html", {
        "filter_form": filter_form,
        "page_obj": page_obj,
    })


@staff_member_required
@permission_required("appointments.delete_appointment", raise_exception=True)
@require_POST
def appointment_delete(request, appointment_id):
    appointment = get_object_or_404(Appointment, pk=appointment_id)
    appointment.delete()
    messages.success(request, "Appointment deleted.")
    return redirect("admin-appointments")


@staff_member_required
@permission_required("appointments.view_appointment", raise_exception=True)
def appointment_detail(request, appointment_id):
    appointment = get_object_or_404(Appointment, pk=appointment_id)
    form = AppointmentUpdateForm(initial={
        "status": appointment.status,
        "appointment_time": appointment.appointment_time,
        "doctor_name": appointment.doctor_name,
        "hospital_name": appointment.hospital_name,
    })

    if request.method == "POST":
        if not request.user.has_perm("appointments.change_appointment"):
            raise PermissionDenied
        form = AppointmentUpdateForm(request.POST)
        if form.is_valid():
            appointment.status = form.cleaned_data["status"]
            appointment.appointment_time = form.cleaned_data["appointment_time"]
            appointment.doctor_name = form.cleaned_data["doctor_name"].strip()
            appointment.hospital_name = form.cleaned_data["hospital_name"].strip()
            appointment.save(update_fields=(
                "status",
                "appointment_time",
                "doctor_name",
                "hospital_name",
            ))
            messages.success(request, "Appointment updated.")
            return redirect("admin-appointment-detail", appointment_id=appointment.pk)

    return render(request, "hospital_admin/appointment_detail.html", {
        "appointment": appointment,
        "form": form,
        "can_change": request.user.has_perm("appointments.change_appointment"),
    })


@staff_member_required
@permission_required("appointments.view_appointment", raise_exception=True)
def appointment_valid_id(request, appointment_id):
    appointment = get_object_or_404(Appointment, pk=appointment_id)
    if not appointment.valid_id:
        raise Http404("This appointment has no uploaded ID.")

    file_handle = default_storage.open(appointment.valid_id.name, "rb")
    return FileResponse(
        file_handle,
        as_attachment=False,
        filename=Path(appointment.valid_id.name).name,
    )


@staff_member_required
def advanced_admin(request):
    stats = []
    if request.user.has_perm("accounts.view_user"):
        stats.append({"label": "User accounts", "value": get_user_model().objects.count(), "icon": "AC"})
    if request.user.has_perm("doctors.view_doctor"):
        stats.append({"label": "Doctors", "value": Doctor.objects.count(), "icon": "DR"})
    if request.user.has_perm("appointments.view_appointment"):
        stats.append({
            "label": "Appointments",
            "value": Appointment.objects.count(),
            "icon": "AP",
        })
    if request.user.has_perm("hospitals.view_hospital"):
        stats.append({"label": "Hospitals", "value": Hospital.objects.count(), "icon": "H"})

    tools = [{
        "title": "Workspace overview",
        "description": "Return to the hospital operations dashboard.",
        "icon": "OV",
        "url": reverse("admin-dashboard"),
    }]
    if request.user.has_perm("doctors.view_doctor"):
        tools.append({
            "title": "Doctor directory",
            "description": "Browse and search doctor profiles in this workspace.",
            "icon": "DR",
            "url": reverse("admin-doctors"),
        })
    if request.user.has_perm("appointments.view_appointment"):
        tools.append({
            "title": "Appointments",
            "description": "Review requests and update their status and assignment.",
            "icon": "AP",
            "url": reverse("admin-appointments"),
        })
    if request.user.has_perm("doctors.view_availability"):
        tools.append({
            "title": "Schedules",
            "description": "Review and update doctor availability.",
            "icon": "SC",
            "url": reverse("admin-schedules"),
        })
    if request.user.has_perm("hospitals.view_hospital"):
        tools.append({
            "title": "Hospitals",
            "description": "Manage hospital locations and contact details.",
            "icon": "H",
            "url": reverse("admin-hospitals"),
        })
    if request.user.has_perm("accounts.view_user"):
        tools.append({
            "title": "User accounts",
            "description": "Review account roles and access settings.",
            "icon": "AC",
            "url": reverse("admin-users"),
        })
    if request.user.has_perm("patients.view_patient"):
        tools.append({
            "title": "Patients",
            "description": "Review patient profiles and emergency contacts.",
            "icon": "PT",
            "url": reverse("admin-patients"),
        })
    if request.user.has_perm("files.view_medicalfile"):
        tools.append({
            "title": "Files",
            "description": "Manage patient documents and medical files.",
            "icon": "FL",
            "url": reverse("admin-files"),
        })
    if request.user.has_perm("doctors.add_doctor") and request.user.has_perm("accounts.add_user"):
        tools.append({
            "title": "Add a doctor",
            "description": "Create a doctor profile and login from this workspace.",
            "icon": "+",
            "url": reverse("admin-doctor-add"),
        })

    return render(request, "hospital_admin/advanced.html", {
        "stats": stats,
        "tools": tools,
    })


@staff_member_required
@permission_required("doctors.view_doctor", raise_exception=True)
def doctor_list(request):
    search = request.GET.get("q", "").strip()
    doctors = Doctor.objects.select_related("user", "hospital")
    if search:
        doctors = doctors.filter(
            Q(user__first_name__icontains=search)
            | Q(user__last_name__icontains=search)
            | Q(user__username__icontains=search)
            | Q(specialization__icontains=search)
            | Q(license_number__icontains=search)
            | Q(hospital__name__icontains=search)
        )
    page_obj = Paginator(doctors.order_by("user__last_name", "user__first_name"), 12).get_page(
        request.GET.get("page")
    )
    return render(request, "hospital_admin/doctors.html", {
        "page_obj": page_obj,
        "search": search,
    })


@staff_member_required
@permission_required(("doctors.add_doctor", "accounts.add_user"), raise_exception=True)
def doctor_create(request):
    if not Hospital.objects.exists():
        messages.error(request, "Add a hospital before creating a doctor profile.")
        if request.user.has_perm("hospitals.add_hospital"):
            return redirect("admin-hospital-add")
        return redirect("admin-doctors")

    form = DoctorCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        doctor = form.save()
        messages.success(request, f"{doctor} was added successfully.")
        return redirect("admin-doctors")
    return render(request, "hospital_admin/doctor_form.html", {"form": form})

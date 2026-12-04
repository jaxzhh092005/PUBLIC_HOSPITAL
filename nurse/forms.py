import re
from decimal import Decimal

from django import forms
from django.utils import timezone

from appointments.forms import InformationForm
from .models import PatientNote, VitalSign
from doctors.models import Doctor


class VitalSignForm(forms.ModelForm):
    blood_pressure = forms.CharField(
        label="Blood pressure",
        max_length=20,
        widget=forms.TextInput(attrs={"placeholder": "mmHg"}),
    )
    pulse_rate = forms.IntegerField(
        label="Heart rate",
        min_value=1,
        max_value=300,
        widget=forms.NumberInput(attrs={"placeholder": "bpm"}),
    )
    temperature = forms.DecimalField(
        label="Temperature",
        min_value=25,
        max_value=45,
        max_digits=5,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"step": "0.01", "placeholder": "°C"}),
    )
    oxygen = forms.IntegerField(
        label="Oxygen saturation",
        min_value=0,
        max_value=100,
        widget=forms.NumberInput(attrs={"placeholder": "%"}),
    )
    weight = forms.DecimalField(
        label="Weight",
        min_value=Decimal("0.1"),
        max_value=Decimal("500"),
        max_digits=5,
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={"step": "0.01", "placeholder": "kg"}),
    )
    height = forms.DecimalField(
        label="Height",
        min_value=Decimal("30"),
        max_value=Decimal("300"),
        max_digits=5,
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={"step": "0.01", "placeholder": "cm"}),
    )
    notes = forms.CharField(
        label="Notes for the doctor",
        required=False,
        widget=forms.Textarea(attrs={"rows": 1, "placeholder": "Optional"}),
    )

    class Meta:
        model = VitalSign
        fields = (
            "blood_pressure",
            "pulse_rate",
            "temperature",
            "oxygen",
            "weight",
            "height",
            "notes",
        )

    def clean_blood_pressure(self):
        value = self.cleaned_data["blood_pressure"].strip()
        match = re.fullmatch(r"(\d{1,3})\s*/\s*(\d{1,3})", value)
        if not match:
            raise forms.ValidationError("Enter blood pressure as systolic/diastolic, such as 120/80.")

        systolic, diastolic = (int(part) for part in match.groups())
        if not 40 <= systolic <= 300:
            raise forms.ValidationError("Systolic pressure must be between 40 and 300 mmHg.")
        if not 20 <= diastolic <= 200:
            raise forms.ValidationError("Diastolic pressure must be between 20 and 200 mmHg.")
        if systolic <= diastolic:
            raise forms.ValidationError("Systolic pressure must be greater than diastolic pressure.")
        return value


class PatientNoteForm(forms.ModelForm):
    class Meta:
        model = PatientNote
        fields = ("text",)
        labels = {"text": "Note"}
        widgets = {
            "text": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": "Write a note for the patient's care team.",
                }
            )
        }


class WalkInAppointmentForm(forms.Form):
    patient_name = forms.CharField(
        label="Patient name",
        max_length=190,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    doctor = forms.ModelChoiceField(
        label="Doctor",
        queryset=Doctor.objects.none(),
    )
    birthdate = forms.DateField(
        label="Birthdate",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    gender = forms.ChoiceField(
        label="Gender",
        choices=(
            ("Male", "Male"),
            ("Female", "Female"),
            ("Prefer not to say", "Prefer not to say"),
        ),
    )
    email = forms.EmailField(label="Email", max_length=254)
    contact_number = forms.CharField(
        label="Contact number",
        max_length=11,
        strip=False,
        validators=InformationForm.base_fields["contact_number"].validators,
        widget=forms.TextInput(attrs={
            "placeholder": "09XXXXXXXXX",
            "inputmode": "numeric",
            "pattern": "[0-9]*",
            "data-digits-only": "true",
        }),
    )
    region = forms.CharField(
        label="Region",
        max_length=100,
        initial="CALABARZON",
        widget=forms.Select(choices=(("", "— select region —"), ("CALABARZON", "CALABARZON"))),
    )
    province = forms.CharField(
        label="Province",
        max_length=100,
        initial="QUEZON",
        widget=forms.Select(choices=(("", "— select province —"), ("QUEZON", "QUEZON"))),
    )
    municipality = forms.CharField(
        label="Municipality",
        max_length=100,
        widget=forms.Select(choices=(("", "— select municipality —"),)),
    )
    barangay = forms.CharField(
        label="Barangay",
        max_length=80,
        widget=forms.Select(choices=(("", "— select barangay —"),)),
    )

    def __init__(self, *args, nurse, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["doctor"].queryset = (
            Doctor.objects.filter(hospital_id=nurse.hospital_id)
            .select_related("user", "hospital")
            .order_by("user__last_name", "user__first_name", "pk")
        )
        self.fields["birthdate"].widget.attrs["max"] = timezone.localdate().isoformat()
        self.patient_name_parts = None
        self.order_fields(
            (
                "patient_name",
                "doctor",
                "birthdate",
                "gender",
                "email",
                "contact_number",
                "region",
                "province",
                "municipality",
                "barangay",
            )
        )

    def clean_birthdate(self):
        birthdate = self.cleaned_data["birthdate"]
        if birthdate > timezone.localdate():
            raise forms.ValidationError("Birthdate cannot be in the future.")
        return birthdate

    def clean_patient_name(self):
        patient_name = self.cleaned_data["patient_name"].strip()
        parts = patient_name.split()
        if not parts:
            raise forms.ValidationError("Enter the patient's name.")

        suffix = ""
        if (
            len(parts) > 1
            and parts[-1].rstrip(".").upper() in {"JR", "SR", "II", "III", "IV", "V"}
        ):
            suffix = parts.pop()

        first_name = parts[0]
        last_name = parts[-1] if len(parts) > 1 else ""
        middle_name = " ".join(parts[1:-1])
        if any(
            len(part) > limit
            for part, limit in (
                (first_name, 60),
                (middle_name, 60),
                (last_name, 60),
                (suffix, 10),
            )
        ):
            raise forms.ValidationError("Please shorten the patient name to fit the appointment record.")

        self.patient_name_parts = (first_name, middle_name, last_name, suffix)
        return " ".join([*parts, suffix] if suffix else parts)

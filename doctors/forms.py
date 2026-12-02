from django import forms

from appointments.models import Appointment

from .models import Availability, Doctor


class DoctorAppointmentUpdateForm(forms.Form):
    status = forms.ChoiceField(choices=Appointment.Status.choices)
    appointment_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
    )


class DoctorSearchForm(forms.Form):
    q = forms.CharField(
        required=False,
        label="Search doctors",
        widget=forms.TextInput(attrs={
            "type": "search",
            "placeholder": "Search by specialty, hospital, or doctor name",
            "aria-label": "Search doctors",
        }),
    )
    specialty = forms.CharField(required=False, widget=forms.HiddenInput())


class AvailabilityForm(forms.ModelForm):
    class Meta:
        model = Availability
        fields = ("day", "start_time", "end_time", "slots")
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "slots": forms.NumberInput(attrs={"min": 1, "step": 1}),
        }
        labels = {"slots": "Slots (patients)"}
        help_texts = {
            "slots": "Maximum number of patients for this availability window."
        }

    def clean(self):
        cleaned_data = super().clean()
        start_time = cleaned_data.get("start_time")
        end_time = cleaned_data.get("end_time")
        if start_time and end_time and end_time <= start_time:
            self.add_error("end_time", "End time must be later than start time.")
        return cleaned_data


class AdminAvailabilityForm(AvailabilityForm):
    doctor = forms.ModelChoiceField(queryset=Doctor.objects.none())

    class Meta(AvailabilityForm.Meta):
        fields = ("doctor", *AvailabilityForm.Meta.fields)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["doctor"].queryset = Doctor.objects.select_related(
            "user", "hospital"
        ).order_by("user__last_name", "user__first_name")
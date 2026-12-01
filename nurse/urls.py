from django.urls import path

from .views import (
    AppointmentsView,
    CheckInAppointmentView,
    CheckInView,
    NurseDashboardRedirectView,
    PatientNoteCreateView,
    RecordTabPartialView,
    RecordsView,
    VitalsView,
    WalkInCreateView,
)

app_name = "nurse"

urlpatterns = [
    path("dashboard/", NurseDashboardRedirectView.as_view(), name="dashboard"),
    path("check-in/", CheckInView.as_view(), name="check_in"),
    path(
        "check-in/<int:appointment_id>/",
        CheckInAppointmentView.as_view(),
        name="check_in_appointment",
    ),
    path("walk-ins/", WalkInCreateView.as_view(), name="walk_in_create"),
    path("vitals/", VitalsView.as_view(), name="vitals"),
    path("records/", RecordsView.as_view(), name="records"),
    path(
        "records/<int:appointment_id>/tab/<str:tab>/",
        RecordTabPartialView.as_view(),
        name="record_partial",
    ),
    path(
        "records/<int:appointment_id>/notes/",
        PatientNoteCreateView.as_view(),
        name="patient_note_create",
    ),
    path("appointments/", AppointmentsView.as_view(), name="appointments"),
]

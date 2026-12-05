from pathlib import Path
import json
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Prefetch, Q
from django.forms import modelformset_factory
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from appointments.models import Appointment
from files.models import MedicalFile
from nurse.forms import PatientNoteForm
from nurse.models import PatientNote, VitalSign
from patients.models import Patient

from .forms import AvailabilityForm, DoctorAppointmentUpdateForm
from .models import Availability, Doctor, Prescription


AvailabilityFormSet = modelformset_factory(
    Availability,
    form=AvailabilityForm,
    extra=1,
    can_delete=True,
)


def _doctor_for_user(user):
    if user.role != "DOCTOR":
        raise PermissionDenied
    return get_object_or_404(Doctor.objects.select_related("user", "hospital"), user=user)


def _legacy_doctor_names(doctor):
    full_name = doctor.user.get_full_name().strip()
    names = {doctor.user.username, f"Dr. {full_name}"}
    if full_name:
        names.add(full_name)
    return names


def _assigned_appointments(doctor):
    assigned_to_doctor = Q()
    for name in _legacy_doctor_names(doctor):
        assigned_to_doctor |= Q(doctor__isnull=True, doctor_name__iexact=name)
    assigned_to_doctor |= Q(doctor=doctor)
    return Appointment.objects.filter(assigned_to_doctor)


def _pending_request_filter(doctor):
    today = timezone.localdate()
    selected_doctor_pending = Q(doctor=doctor)
    for name in _legacy_doctor_names(doctor):
        selected_doctor_pending |= Q(doctor__isnull=True, doctor_name__iexact=name)
    selected_doctor_pending &= Q(
        status=Appointment.Status.PENDING,
        appointment_date__gte=today,
    )
    unassigned_pending = Q(
        doctor__isnull=True,
        doctor_name="",
        specialization__iexact=doctor.specialization,
        status=Appointment.Status.PENDING,
        appointment_date__gte=today,
    )
    return selected_doctor_pending | unassigned_pending


def _pending_appointment_requests(doctor):
    return Appointment.objects.filter(_pending_request_filter(doctor))


def _queue_appointments(doctor):
    today = timezone.localdate()
    arrived_for_doctor = Q(
        doctor=doctor,
        appointment_date=today,
        status=Appointment.Status.CONFIRMED,
        arrival_time__isnull=False,
    )
    legacy_arrived_for_doctor = Q(
        doctor__isnull=True,
        doctor_name__iexact=f"Dr. {doctor.user.get_full_name() or doctor.user.username}",
        hospital_name__iexact=doctor.hospital.name,
        specialization__iexact=doctor.specialization,
        appointment_date=today,
        status=Appointment.Status.CONFIRMED,
        arrival_time__isnull=False,
    )
    return Appointment.objects.filter(
        _pending_request_filter(doctor) | arrived_for_doctor | legacy_arrived_for_doctor
    )


@login_required(login_url="signin:login")
def doctor_dashboard(request):
    doctor = _doctor_for_user(request.user)
    section = request.GET.get("section", "appointments")
    if section not in {"appointments", "records", "queue", "availability"}:
        section = "appointments"

    today = timezone.localdate()
    context = {
        "doctor": doctor,
        "section": section,
        "today": today,
    }

    if section == "appointments":
        appointment_view = request.GET.get("view", "today")
        if appointment_view not in {"today", "upcoming", "completed"}:
            appointment_view = "today"
        appointments = _assigned_appointments(doctor).exclude(
            status=Appointment.Status.PENDING
        )
        if appointment_view == "today":
            appointments = appointments.filter(appointment_date=today)
        elif appointment_view == "upcoming":
            appointments = appointments.filter(appointment_date__gt=today)
        else:
            appointments = appointments.filter(appointment_date__lt=today)
        context.update({
            "appointment_view": appointment_view,
            "appointments": appointments.prefetch_related(
                Prefetch(
                    "vitals",
                    queryset=VitalSign.objects.order_by("-created_at", "-pk")[:1],
                    to_attr="latest_vitals",
                )
            ).order_by("appointment_date", "appointment_time"),
        })
    elif section == "queue":
        context["queue"] = _queue_appointments(doctor).order_by(
            "appointment_date", "appointment_time", "created_at"
        )
    elif section == "records":
        assigned = _assigned_appointments(doctor)
        assigned = assigned.filter(vitals__isnull=False).distinct()
        search = request.GET.get("q", "").strip()
        records = assigned
        if search:
            records = records.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(email__icontains=search)
                | Q(contact_number__icontains=search)
            )
        records = records.order_by("-appointment_date", "-appointment_time")

        record_tab = request.GET.get("tab", "history")
        if record_tab not in {"history", "prescription", "lab", "notes"}:
            record_tab = "history"

        selected_record = None
        selected_record_id = request.GET.get("record")
        if selected_record_id:
            selected_record = records.filter(pk=selected_record_id).first()
        adding_note = request.method == "POST" and request.POST.get("action") == "add_note"
        if selected_record is None and not adding_note:
            selected_record = records.first()
        if adding_note and selected_record is None:
            raise Http404("Patient record not found.")

        note_form = PatientNoteForm(request.POST if adding_note else None)
        if adding_note:
            record_tab = "notes"
            if note_form.is_valid():
                note = note_form.save(commit=False)
                note.patient = (
                    Patient.objects.filter(user_id=selected_record.user_id).first()
                    if selected_record.user_id
                    else None
                )
                note.appointment = selected_record
                note.doctor_author = doctor
                note.save()
                messages.success(request, "Patient note saved.")
                notes_query = {
                    "section": "records",
                    "record": selected_record.pk,
                    "tab": "notes",
                }
                if search:
                    notes_query["q"] = search
                return redirect(
                    f"{reverse('doctor-dashboard')}?{urlencode(notes_query)}"
                )

        selected_history = Appointment.objects.none()
        selected_vitals = VitalSign.objects.none()
        selected_notes = PatientNote.objects.none()
        selected_files = MedicalFile.objects.none()
        selected_prescription = None
        if selected_record:
            selected_history = assigned.filter(
                birthdate=selected_record.birthdate,
                first_name__iexact=selected_record.first_name,
                last_name__iexact=selected_record.last_name,
                vitals__isnull=False,
            ).distinct().order_by("-appointment_date", "-appointment_time")
            selected_vitals = VitalSign.objects.filter(
                appointment__in=selected_history
            ).select_related("appointment", "recorded_by__user").order_by("-created_at")
            selected_notes = PatientNote.objects.filter(
                appointment__in=selected_history
            ).select_related(
                "appointment",
                "author__user",
                "doctor_author__user",
            ).order_by("-created_at")
            selected_files = MedicalFile.objects.filter(
                patient__user__appointments__in=selected_history
            ).select_related("patient__user").distinct().order_by("-uploaded_at")
            selected_prescription = Prescription.objects.filter(
                appointment=selected_record,
                doctor=doctor,
            ).first()

        context.update({
            "search": search,
            "records": records,
            "record_tab": record_tab,
            "selected_record": selected_record,
            "selected_history": selected_history,
            "selected_vitals": selected_vitals,
            "selected_notes": selected_notes,
            "note_form": note_form,
            "selected_files": selected_files,
            "prescription_files": selected_files.filter(file_type="PRESCRIPTION"),
            "lab_files": selected_files.filter(file_type="LAB"),
            "selected_prescription": selected_prescription,
        })
    else:
        formset = AvailabilityFormSet(
            request.POST or None,
            queryset=Availability.objects.filter(doctor=doctor).order_by("day", "start_time"),
            prefix="availability",
        )
        if request.method == "POST":
            if formset.is_valid():
                with transaction.atomic():
                    schedules = formset.save(commit=False)
                    for deleted in formset.deleted_objects:
                        deleted.delete()
                    for schedule in schedules:
                        schedule.doctor = doctor
                        schedule.save()
                messages.success(request, "Your weekly availability was saved.")
                return redirect(f"{reverse('doctor-dashboard')}?section=availability")
            messages.error(request, "Check the schedule details and try again.")
        context["availability_formset"] = formset

    return render(request, "doctor_portal/dashboard.html", context)


@login_required(login_url="signin:login")
@require_POST
def save_prescription(request, appointment_id):
    doctor = _doctor_for_user(request.user)
    appointment = get_object_or_404(
        _assigned_appointments(doctor),
        pk=appointment_id,
    )
    try:
        medications = json.loads(request.POST.get("medications", "[]"))
    except json.JSONDecodeError:
        medications = []

    if not isinstance(medications, list):
        medications = []

    status = (
        Prescription.Status.SENT
        if request.POST.get("status") == "sent"
        else Prescription.Status.DRAFT
    )
    prescription, _ = Prescription.objects.update_or_create(
        appointment=appointment,
        doctor=doctor,
        defaults={
            "allergies": request.POST.get("allergies", "").strip(),
            "medications": medications,
            "instructions": request.POST.get("instructions", "").strip(),
            "diagnosis": request.POST.get("diagnosis", "").strip(),
            "status": status,
        },
    )

    messages.success(
        request,
        "Prescription sent to the patient."
        if status == Prescription.Status.SENT
        else "Prescription draft saved.",
    )
    return redirect(
        f"{reverse('doctor-dashboard')}?section=records&record={appointment.pk}&tab=prescription"
    )


@login_required(login_url="signin:login")
@require_POST
def accept_appointment(request, appointment_id):
    doctor = _doctor_for_user(request.user)
    with transaction.atomic():
        appointment = get_object_or_404(
            _pending_appointment_requests(doctor).select_for_update(),
            pk=appointment_id,
        )
        appointment.doctor = doctor
        appointment.doctor_name = f"Dr. {doctor.user.get_full_name() or doctor.user.username}"
        appointment.hospital_name = doctor.hospital.name
        appointment.status = Appointment.Status.ACCEPTED
        appointment.save(
            update_fields=("doctor", "doctor_name", "hospital_name", "status")
        )
        messages.success(request, f"Appointment for {appointment.first_name} {appointment.last_name} accepted.")
        if appointment.appointment_date == timezone.localdate():
            appointment_view = "today"
        elif appointment.appointment_date > timezone.localdate():
            appointment_view = "upcoming"
        else:
            appointment_view = "completed"
        return HttpResponseRedirect(
            f"{reverse('doctor-dashboard')}?section=appointments&view={appointment_view}"
        )


@login_required(login_url="signin:login")
def doctor_appointment_detail(request, appointment_id):
    doctor = _doctor_for_user(request.user)
    appointment_view = request.GET.get("view", request.POST.get("view", "today"))
    is_ajax_request = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    if appointment_view not in {"today", "upcoming", "completed"}:
        appointment_view = "today"
    appointment = get_object_or_404(
        _assigned_appointments(doctor)
        .select_related("doctor", "doctor__user", "doctor__hospital")
        .prefetch_related(
            Prefetch(
                "vitals",
                queryset=VitalSign.objects.order_by("-created_at", "-pk")[:1],
                to_attr="latest_vitals",
            )
        ),
        pk=appointment_id,
    )
    form = DoctorAppointmentUpdateForm(initial={
        "status": appointment.status,
        "appointment_time": appointment.appointment_time,
    })

    if request.method == "POST":
        form = DoctorAppointmentUpdateForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Check the appointment details and try again.")
        else:
            with transaction.atomic():
                locked_appointment = get_object_or_404(
                    _assigned_appointments(doctor).select_for_update(),
                    pk=appointment_id,
                )
                locked_appointment.status = form.cleaned_data["status"]
                locked_appointment.appointment_time = form.cleaned_data["appointment_time"]
                locked_appointment.save(update_fields=("status", "appointment_time"))
            appointment.status = locked_appointment.status
            appointment.appointment_time = locked_appointment.appointment_time
            messages.success(request, "Appointment updated.")
            if not is_ajax_request:
                return redirect(
                    f"{reverse('doctor-appointment-detail', args=[appointment.pk])}?view={appointment_view}"
                )
            form = DoctorAppointmentUpdateForm(initial={
                "status": appointment.status,
                "appointment_time": appointment.appointment_time,
            })

    context = {
        "doctor": doctor,
        "appointment": appointment,
        "appointment_view": appointment_view,
        "form": form,
    }
    if request.GET.get("partial") == "1":
        return render(request, "doctor_portal/appointment_detail_content.html", context)
    return render(request, "doctor_portal/appointment_detail.html", context)


@login_required(login_url="signin:login")
def doctor_appointment_valid_id(request, appointment_id):
    doctor = _doctor_for_user(request.user)
    appointment = get_object_or_404(
        _assigned_appointments(doctor),
        pk=appointment_id,
    )
    if not appointment.valid_id:
        raise Http404("This appointment has no uploaded ID.")

    file_handle = default_storage.open(appointment.valid_id.name, "rb")
    return FileResponse(
        file_handle,
        as_attachment=False,
        filename=Path(appointment.valid_id.name).name,
    )

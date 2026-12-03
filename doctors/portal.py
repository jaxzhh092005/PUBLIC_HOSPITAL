from pathlib import Path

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
from nurse.models import VitalSign

from .forms import AvailabilityForm, DoctorAppointmentUpdateForm
from .models import Availability, Doctor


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


def _assigned_appointments(doctor):
    full_name = doctor.user.get_full_name().strip()
    names = {doctor.user.username, f"Dr. {full_name}"}
    if full_name:
        names.add(full_name)
    assigned_to_doctor = Q()
    for name in names:
        assigned_to_doctor |= Q(doctor_name__iexact=name)
    return Appointment.objects.filter(assigned_to_doctor)


def _queue_appointments(doctor):
    return Appointment.objects.filter(
        doctor_name="",
        hospital_name__iexact=doctor.hospital.name,
        specialization__iexact=doctor.specialization,
        status=Appointment.Status.PENDING,
        appointment_date__gte=timezone.localdate(),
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
        appointments = _assigned_appointments(doctor)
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
        search = request.GET.get("q", "").strip()
        records = assigned
        if search:
            records = records.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(email__icontains=search)
                | Q(contact_number__icontains=search)
            )
        context.update({
            "search": search,
            "records": records.order_by("-appointment_date", "-appointment_time"),
            "medical_files": MedicalFile.objects.filter(
                patient__user__appointments__in=assigned
            ).select_related("patient__user").distinct().order_by("-uploaded_at"),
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
def accept_appointment(request, appointment_id):
    doctor = _doctor_for_user(request.user)
    with transaction.atomic():
        appointment = get_object_or_404(
            _queue_appointments(doctor).select_for_update(),
            pk=appointment_id,
        )
        appointment.doctor = doctor
        appointment.doctor_name = f"Dr. {doctor.user.get_full_name() or doctor.user.username}"
        appointment.hospital_name = doctor.hospital.name
        appointment.status = Appointment.Status.CONFIRMED
        appointment.save(
            update_fields=("doctor", "doctor_name", "hospital_name", "status")
        )
    messages.success(request, f"Appointment for {appointment.first_name} {appointment.last_name} accepted.")
    return HttpResponseRedirect(f"{reverse('doctor-dashboard')}?section=queue")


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

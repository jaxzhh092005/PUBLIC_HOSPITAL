from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.utils import timezone

from appointments.models import Appointment
from doctors.models import Availability, Doctor

from .forms import RescheduleDateForm


def _my_appointments(request):
    """Only the patient's own bookings: their account's, plus ones made in this browser session."""
    ids = request.session.get("my_appointments", [])
    owned = Q(pk__in=ids)
    if request.user.is_authenticated:
        owned |= Q(user=request.user)
    return Appointment.objects.filter(owned)


def booking_list(request):
    appointments = _my_appointments(request)
    qs = appointments
    query = request.GET.get("q", "").strip()
    selected_hospital = request.GET.get("hospital", "").strip()
    status = request.GET.get("status", "")

    if query:
        qs = qs.filter(
            Q(doctor_name__icontains=query) | Q(specialization__icontains=query)
            | Q(hospital_name__icontains=query)
        )
    if selected_hospital:
        qs = qs.filter(hospital_name=selected_hospital)
    if status in Appointment.Status.values:
        qs = qs.filter(status=status)

    return render(request, "bookings/list.html", {
        "appointments": qs.order_by("appointment_date", "appointment_time"),
        "q": query,
        "hospitals": appointments.exclude(hospital_name="").order_by("hospital_name")
        .values_list("hospital_name", flat=True).distinct(),
        "selected_hospital": selected_hospital,
        "status": status,
        "statuses": Appointment.Status.choices,
        "today": timezone.localdate(),
        "tomorrow": timezone.localdate() + timedelta(days=1),
    })


def booking_detail(request, pk):
    appointment = get_object_or_404(_my_appointments(request), pk=pk)
    return render(request, "bookings/detail.html", {"a": appointment})


def _available_doctors(appointment):
    if appointment.doctor_id:
        return Doctor.objects.filter(pk=appointment.doctor_id)

    doctors = Doctor.objects.select_related("user").filter(
        specialization__iexact=appointment.specialization,
    )
    if appointment.hospital_name:
        doctors = doctors.filter(hospital__name__iexact=appointment.hospital_name)

    if appointment.doctor_name:
        assigned_name = appointment.doctor_name.strip().casefold()
        matching_ids = []
        for doctor in doctors:
            full_name = doctor.user.get_full_name().strip()
            username = doctor.user.username.strip()
            aliases = {
                username.casefold(),
                full_name.casefold(),
                f"Dr. {full_name or username}".casefold(),
            }
            if assigned_name in aliases:
                matching_ids.append(doctor.pk)
        doctors = doctors.filter(pk__in=matching_ids)

    return doctors


def _available_weekdays(appointment):
    schedules = Availability.objects.filter(doctor__in=_available_doctors(appointment))
    return set(schedules.values_list("day", flat=True))


def _available_times(appointment, selected_date):
    doctors = list(_available_doctors(appointment).select_related("user"))
    weekday = selected_date.strftime("%A").upper()
    schedules = list(
        Availability.objects.filter(doctor__in=doctors, day=weekday).select_related("doctor")
    )
    if not schedules:
        return []

    daily_capacity = sum(schedule.slots for schedule in schedules)
    booked_appointments = Appointment.objects.filter(
        appointment_date=selected_date,
    ).exclude(status=Appointment.Status.CANCELLED).exclude(pk=appointment.pk)
    available = set()

    for doctor in doctors:
        doctor_schedules = [schedule for schedule in schedules if schedule.doctor_id == doctor.pk]
        if not doctor_schedules:
            continue

        doctor_bookings = booked_appointments.filter(
            Q(doctor=doctor) | Q(doctor__isnull=True, doctor_name=str(doctor))
        )
        if doctor_bookings.count() >= sum(schedule.slots for schedule in doctor_schedules):
            continue

        occupied_times = set(
            doctor_bookings.exclude(appointment_time__isnull=True)
            .values_list("appointment_time", flat=True)
        )
        for schedule in doctor_schedules:
            cursor = datetime.combine(selected_date, schedule.start_time)
            end = datetime.combine(selected_date, schedule.end_time)
            while cursor < end:
                slot = cursor.time()
                if slot not in occupied_times:
                    available.add(slot)
                cursor += timedelta(minutes=30)

    return sorted(available)


@login_required(login_url="signin:login")
def reschedule(request, pk):
    appointment = get_object_or_404(_my_appointments(request), pk=pk)
    if (
        appointment.status == Appointment.Status.CANCELLED
        or appointment.appointment_date < timezone.localdate()
    ):
        messages.error(request, "Only upcoming appointments can be rescheduled.")
        return redirect("bookings:detail", pk=appointment.pk)

    available_days = _available_weekdays(appointment)
    requested_date = parse_date(
        request.POST.get("date", "") if request.method == "POST"
        else request.GET.get("date", "")
    )
    available_times = (
        _available_times(appointment, requested_date)
        if requested_date and requested_date.strftime("%A").upper() in available_days
        and requested_date != appointment.appointment_date
        and requested_date >= timezone.localdate()
        else []
    )
    form = RescheduleDateForm(
        request.POST or None,
        available_days=available_days,
        current_date=appointment.appointment_date,
        available_times=available_times,
        initial={"date": requested_date} if requested_date else None,
    )

    if request.method == "POST" and form.is_valid():
        appointment.appointment_date = form.cleaned_data["date"]
        appointment.appointment_time = form.cleaned_data["time"]
        appointment.reschedule_reason = form.cleaned_data["reason"]
        appointment.save(
            update_fields=("appointment_date", "appointment_time", "reschedule_reason")
        )
        messages.success(request, "Your appointment date and time have been updated.")
        return redirect("bookings:detail", pk=appointment.pk)

    return render(request, "bookings/reschedule.html", {
        "a": appointment,
        "form": form,
        "available_days": available_days,
        "selected_date": requested_date,
        "available_times": available_times,
        "min_date": timezone.localdate().isoformat(),
        "selected_time": request.POST.get("time", "") if request.method == "POST" else "",
    })
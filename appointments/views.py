from datetime import date

import os
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET

from .forms import SPECIALIZATIONS, DateForm, DocumentsForm, InformationForm, SpecializationForm
from .models import Appointment
from .steps import STEPS, get_step, next_url_name, prev_url_name
from doctors.models import Doctor


BOOKING_SESSION_KEYS = (
    "booking_doctor_id",
    "specialization",
    "appointment_date",
    "patient_info",
    "valid_id",
)


def _context(number, **extra):
    return {
        "steps": STEPS,
        "current": number,
        "step": get_step(number),
        "back_url": prev_url_name(number),
        **extra,
    }


def start_doctor_booking(request, doctor_id):
    doctor = get_object_or_404(Doctor, pk=doctor_id)
    for key in BOOKING_SESSION_KEYS:
        request.session.pop(key, None)
    request.session["booking_doctor_id"] = doctor.pk
    request.session["specialization"] = doctor.specialization
    return redirect("appointments:step1")


def _booking_doctor(request):
    doctor_id = request.session.get("booking_doctor_id")
    if not doctor_id:
        return None
    return (
        Doctor.objects.select_related("user", "hospital")
        .prefetch_related("availability_set")
        .filter(pk=doctor_id)
        .first()
    )


def _remaining_appointment_slots(doctor, appointment_date):
    day = appointment_date.strftime("%A").upper()
    capacity = sum(
        schedule.slots
        for schedule in doctor.availability_set.all()
        if schedule.day == day
    )
    booked = (
        Appointment.objects.filter(
            appointment_date=appointment_date,
        )
        .filter(Q(doctor=doctor) | Q(doctor__isnull=True, doctor_name=str(doctor)))
        .exclude(status=Appointment.Status.CANCELLED)
        .count()
    )
    return max(capacity - booked, 0)


@login_required(login_url="signin:login")
def step1(request):
    doctor = _booking_doctor(request)
    if request.session.get("booking_doctor_id") and doctor is None:
        request.session.pop("booking_doctor_id", None)
        request.session.pop("specialization", None)

    if doctor:
        if request.method == "POST":
            request.session["specialization"] = doctor.specialization
            return redirect(next_url_name(1))
        return render(
            request,
            "appointments/step1.html",
            _context(1, selected_doctor=doctor),
        )

    initial = {"specialization": request.session.get("specialization", "")}
    form = SpecializationForm(
        request.POST or None,
        initial=initial,
        doctor_specialization=doctor.specialization if doctor else None,
    )

    if request.method == "POST" and form.is_valid():
        request.session["specialization"] = form.cleaned_data["specialization"]
        return redirect(next_url_name(1))

    return render(request, "appointments/step1.html", _context(1, form=form))


@login_required(login_url="signin:login")
def step2(request):
    # Steps must be done in order: send the patient back if step 1 is missing.
    if not request.session.get("specialization"):
        return redirect("appointments:step1")

    doctor = _booking_doctor(request)
    if request.session.get("booking_doctor_id") and doctor is None:
        request.session.pop("booking_doctor_id", None)
        request.session.pop("specialization", None)
        return redirect("appointments:step1")

    saved = request.session.get("appointment_date")
    initial = {"date": date.fromisoformat(saved)} if saved else None
    availability = list(doctor.availability_set.all()) if doctor else []
    allowed_weekdays = (
        [schedule.day for schedule in availability] if doctor else None
    )
    form = DateForm(
        request.POST or None,
        initial=initial,
        allowed_weekdays=allowed_weekdays,
    )

    if request.method == "POST" and form.is_valid():
        selected_date = form.cleaned_data["date"]
        if doctor and _remaining_appointment_slots(doctor, selected_date) == 0:
            form.add_error(
                "date",
                "This doctor has no appointment slots left on the selected date.",
            )
        else:
            request.session["appointment_date"] = selected_date.isoformat()
            return redirect(next_url_name(2))

    context = _context(2, form=form, doctor=doctor, availability=availability)
    if doctor:
        context["step"] = {**get_step(2), "label": "Availability"}
    return render(request, "appointments/step2.html", context)


@require_GET
@login_required(login_url="signin:login")
def doctor_slots(request, doctor_id):
    doctor = get_object_or_404(
        Doctor.objects.select_related("user").prefetch_related("availability_set"),
        pk=doctor_id,
    )
    weekdays = [schedule.day for schedule in doctor.availability_set.all()]
    form = DateForm(
        {"date": request.GET.get("date", "")},
        allowed_weekdays=weekdays,
    )
    if not form.is_valid():
        return JsonResponse(
            {"error": form.errors["date"][0]},
            status=400,
        )

    return JsonResponse({
        "remaining_slots": _remaining_appointment_slots(
            doctor,
            form.cleaned_data["date"],
        ),
    })


@login_required(login_url="signin:login")
def step3(request):
    if not request.session.get("appointment_date"):
        return redirect("appointments:step2")

    saved = request.session.get("patient_info")
    initial = {}
    if saved:
        initial = {**saved, "birthdate": date.fromisoformat(saved["birthdate"])}
    initial["email"] = request.user.email or initial.get("email", "")
    form = InformationForm(request.POST or None, initial=initial)

    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        data["birthdate"] = data["birthdate"].isoformat()  # sessions store JSON
        request.session["patient_info"] = data
        return redirect(next_url_name(3))

    return render(request, "appointments/step3.html", _context(3, form=form))


@login_required(login_url="signin:login")
def step4(request):
    if not request.session.get("patient_info"):
        return redirect("appointments:step3")

    existing = request.session.get("valid_id")
    if existing and not default_storage.exists(existing["path"]):
        existing = None  # file was cleaned up; ask again
        request.session.pop("valid_id", None)

    form = DocumentsForm(request.POST or None, request.FILES or None, has_existing=bool(existing))

    if request.method == "POST" and form.is_valid():
        upload = form.cleaned_data["valid_id"]
        if upload:
            if existing:
                default_storage.delete(existing["path"])
            ext = ".png" if upload.image.format == "PNG" else ".jpg"
            path = default_storage.save(f"appointment_ids/{uuid.uuid4().hex}{ext}", upload)
            request.session["valid_id"] = {"path": path, "name": os.path.basename(upload.name)}
        return redirect(next_url_name(4))

    return render(request, "appointments/step4.html", _context(4, form=form, existing=existing))


SESSION_KEYS = BOOKING_SESSION_KEYS


@login_required(login_url="signin:login")
def step5(request):
    spec = request.session.get("specialization")
    appt_date = request.session.get("appointment_date")
    info = request.session.get("patient_info")
    id_file = request.session.get("valid_id")

    # Send the patient back to the first step that is still missing.
    for value, name in ((spec, "step1"), (appt_date, "step2"), (info, "step3"), (id_file, "step4")):
        if not value:
            return redirect(f"appointments:{name}")

    spec_label = dict(SPECIALIZATIONS).get(spec, spec)
    doctor = _booking_doctor(request)

    if request.method == "POST":
        with transaction.atomic():
            appointment_date = date.fromisoformat(appt_date)
            if doctor and _remaining_appointment_slots(doctor, appointment_date) == 0:
                messages.error(
                    request,
                    "This doctor has no appointment slots left on the selected date. Please choose another date.",
                )
                return redirect("appointments:step2")
            appt = Appointment.objects.create(
                user=request.user if request.user.is_authenticated else None,
                specialization=spec_label,
                appointment_date=appointment_date,
                doctor=doctor,
                doctor_name=str(doctor) if doctor else "",
                hospital_name=doctor.hospital.name if doctor else "",
                last_name=info["last_name"],
                first_name=info["first_name"],
                middle_name=info.get("middle_name", ""),
                suffix=info.get("suffix", ""),
                birthdate=date.fromisoformat(info["birthdate"]),
                gender=info["gender"],
                email=info["email"],
                contact_number=info["contact_number"],
                region=info["region"],
                province=info["province"],
                municipality=info["municipality"],
                barangay=info["barangay"],
                street="",
                valid_id=id_file["path"],  # already saved in step 4
            )
        # Lets this browser see its own booking even without a login.
        request.session["my_appointments"] = [*request.session.get("my_appointments", []), appt.pk]
        for key in SESSION_KEYS:
            request.session.pop(key, None)
        if doctor:
            messages.success(
                request,
                f"Your appointment request has been sent to {doctor} for review.",
            )
        else:
            messages.success(
                request,
                "Your appointment request has been sent to doctors matching your "
                "specialization for review.",
            )
        return redirect(next_url_name(5))

    name_parts = [info["first_name"], info.get("middle_name"), info["last_name"], info.get("suffix")]
    address_parts = [info["barangay"], info["municipality"],
                     None if info["province"] == "N/A" else info["province"], info["region"]]
    review = {
        "specialization": spec_label,
        "doctor": str(doctor) if doctor else "",
        "date": date.fromisoformat(appt_date),
        "full_name": " ".join(p for p in name_parts if p),
        "birthdate": date.fromisoformat(info["birthdate"]),
        "gender": info["gender"],
        "email": info["email"],
        "mobile": info["contact_number"],
        "address": ", ".join(p for p in address_parts if p),
    }
    return render(
        request,
        "appointments/step5.html",
        _context(5, review=review, doctor=doctor),
    )
from django.contrib import messages
from django.db import transaction
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import RedirectView, TemplateView, View

from appointments.models import Appointment
from files.models import MedicalFile
from patients.models import Patient

from .forms import PatientNoteForm, VitalSignForm, WalkInAppointmentForm
from .mixins import NurseRequiredMixin
from .models import Nurse, PatientNote, VitalSign


RECORD_TABS = {
    "history": "nurse/partials/records_history.html",
    "vitals": "nurse/partials/records_vitals.html",
    "files": "nurse/partials/records_files.html",
    "notes": "nurse/partials/records_notes.html",
}


def _nurse_for_user(user):
    return get_object_or_404(
        Nurse.objects.select_related("hospital"),
        user=user,
    )


def _appointment_search_filter(query):
    return (
        Q(first_name__icontains=query)
        | Q(middle_name__icontains=query)
        | Q(last_name__icontains=query)
        | Q(email__icontains=query)
        | Q(contact_number__icontains=query)
        | Q(specialization__icontains=query)
        | Q(doctor_name__icontains=query)
        | Q(status__icontains=query)
        | Q(user__first_name__icontains=query)
        | Q(user__last_name__icontains=query)
        | Q(user__username__icontains=query)
        | Q(doctor__user__first_name__icontains=query)
        | Q(doctor__user__last_name__icontains=query)
        | Q(doctor__user__username__icontains=query)
    )


def _nurse_hospital_appointment_filter(nurse, *, prefix=""):
    return (
        Q(**{f"{prefix}doctor__hospital_id": nurse.hospital_id})
        | Q(
            **{
                f"{prefix}doctor__isnull": True,
                f"{prefix}hospital_name__iexact": nurse.hospital.name,
            }
        )
    )


def _check_in_appointments(nurse, today):
    return (
        Appointment.objects.filter(
            _nurse_hospital_appointment_filter(nurse),
        )
        .filter(Q(appointment_date=today) | Q(status=Appointment.Status.CONFIRMED))
        .select_related("doctor", "doctor__user", "user")
        .order_by("appointment_date", "appointment_time", "pk")
    )


def _arrived_appointments(nurse, *, today=None):
    appointments = Appointment.objects.filter(
        _nurse_hospital_appointment_filter(nurse),
        status=Appointment.Status.ARRIVED,
    )
    if today is not None:
        appointments = appointments.filter(appointment_date=today)
    return appointments.select_related("doctor", "doctor__user", "user").order_by(
        "-appointment_date",
        "appointment_time",
        "pk",
    )


def _arrived_appointment_for_nurse(nurse, appointment_id, *, today=None):
    return get_object_or_404(
        _arrived_appointments(nurse, today=today),
        pk=appointment_id,
    )


def _patient_identity(appointment):
    return (
        appointment.first_name.strip().casefold(),
        appointment.middle_name.strip().casefold(),
        appointment.last_name.strip().casefold(),
        appointment.suffix.strip().casefold(),
        appointment.birthdate,
    )


def _same_patient_appointment_filter(appointment):
    return Q(
        first_name__iexact=appointment.first_name.strip(),
        middle_name__iexact=appointment.middle_name.strip(),
        last_name__iexact=appointment.last_name.strip(),
        suffix__iexact=appointment.suffix.strip(),
        birthdate=appointment.birthdate,
    )


def _records_patient_list(nurse):
    appointments = Appointment.objects.filter(
        _nurse_hospital_appointment_filter(nurse),
    ).select_related(
        "doctor",
        "doctor__user",
        "user",
    ).order_by(
        "-appointment_date",
        "-appointment_time",
        "-pk",
    )
    representatives = {}
    for appointment in appointments:
        identity = _patient_identity(appointment)
        representative = representatives.get(identity)
        if representative is None or (
            appointment.status == Appointment.Status.ARRIVED
            and representative.status != Appointment.Status.ARRIVED
        ):
            representatives[identity] = appointment
    return sorted(
        representatives.values(),
        key=lambda appointment: appointment.patient_name.casefold(),
    )


def _records_appointment_for_nurse(nurse, appointment_id):
    return get_object_or_404(
        Appointment.objects.filter(
            _nurse_hospital_appointment_filter(nurse),
        ),
        pk=appointment_id,
    )


def _patient_for_appointment(appointment):
    if not appointment.user_id:
        return None
    return Patient.objects.filter(user_id=appointment.user_id).first()


def _patient_age(birthdate, today):
    if not birthdate:
        return None
    return today.year - birthdate.year - (
        (today.month, today.day) < (birthdate.month, birthdate.day)
    )


def _check_in_context(nurse, walk_in_form=None, search=""):
    today = timezone.localdate()
    appointments = _check_in_appointments(nurse, today).annotate(
        has_vitals=Exists(
            VitalSign.objects.filter(appointment_id=OuterRef("pk"))
        )
    )
    if search:
        appointments = appointments.filter(_appointment_search_filter(search))
    return {
        "nurse": nurse,
        "today": today,
        "appointments": appointments,
        "search": search,
        "walk_in_form": (
            walk_in_form
            if walk_in_form is not None
            else WalkInAppointmentForm(nurse=nurse)
        ),
    }


def _vitals_context(nurse, appointment_id=None, vital_form=None):
    today = timezone.localdate()
    appointments = _arrived_appointments(nurse, today=today)
    selected_appointment = (
        _arrived_appointment_for_nurse(nurse, appointment_id, today=today)
        if appointment_id
        else appointments.first()
    )
    patient = _patient_for_appointment(selected_appointment) if selected_appointment else None
    birthdate = (
        patient.birthdate
        if patient
        else selected_appointment.birthdate if selected_appointment else None
    )
    return {
        "nurse": nurse,
        "today": today,
        "arrived_appointments": appointments,
        "selected_appointment": selected_appointment,
        "patient_age": _patient_age(birthdate, today),
        "patient_id_label": (
            str(patient.pk)
            if patient
            else f"Visit {selected_appointment.pk}" if selected_appointment else ""
        ),
        "vital_form": vital_form if vital_form is not None else VitalSignForm(),
    }


def _record_tab_context(nurse, appointment):
    patient = _patient_for_appointment(appointment)
    history = Appointment.objects.filter(
        _nurse_hospital_appointment_filter(nurse),
    ).filter(
        _same_patient_appointment_filter(appointment),
    ).select_related(
        "doctor",
        "doctor__user",
        "user",
    ).order_by(
        "-appointment_date",
        "-appointment_time",
    )
    history_ids = history.values("pk")
    vital_filter = Q(appointment_id__in=history_ids)
    note_filter = Q(appointment_id__in=history_ids)

    vitals = (
        VitalSign.objects.filter(vital_filter)
        .select_related("patient__user", "appointment", "recorded_by__user")
        .distinct()
        .order_by("-created_at", "-pk")
    )
    files = (
        MedicalFile.objects.filter(patient=patient).select_related("patient__user").order_by(
            "-uploaded_at",
            "-pk",
        )
        if patient
        else MedicalFile.objects.none()
    )
    notes = (
        PatientNote.objects.filter(note_filter)
        .select_related(
            "patient__user",
            "appointment",
            "author__user",
            "doctor_author__user",
        )
        .distinct()
        .order_by("-created_at", "-pk")
    )
    return {
        "appointment": appointment,
        "patient": patient,
        "history": history,
        "vitals": vitals,
        "files": files,
        "notes": notes,
    }


def _records_context(
    nurse,
    appointment_id=None,
    tab="history",
    note_form=None,
    note_modal_open=False,
):
    patient_appointments = _records_patient_list(nurse)
    if appointment_id:
        requested_appointment = _records_appointment_for_nurse(nurse, appointment_id)
        selected_identity = _patient_identity(requested_appointment)
        selected_appointment = next(
            (
                appointment
                for appointment in patient_appointments
                if _patient_identity(appointment) == selected_identity
            ),
            requested_appointment,
        )
    else:
        selected_appointment = next(
            (
                appointment
                for appointment in patient_appointments
                if appointment.status == Appointment.Status.ARRIVED
            ),
            patient_appointments[0] if patient_appointments else None,
        )

    if tab not in RECORD_TABS:
        tab = "history"

    today = timezone.localdate()
    patient = _patient_for_appointment(selected_appointment) if selected_appointment else None
    birthdate = (
        patient.birthdate
        if patient
        else selected_appointment.birthdate if selected_appointment else None
    )
    context = {
        "nurse": nurse,
        "today": today,
        "patient_appointments": patient_appointments,
        "selected_appointment": selected_appointment,
        "patient": patient,
        "patient_age": _patient_age(birthdate, today),
        "patient_id_label": (
            str(patient.pk)
            if patient
            else f"Visit {selected_appointment.pk}" if selected_appointment else ""
        ),
        "tab": tab,
        "record_tab_labels": (
            ("history", "History"),
            ("vitals", "Vitals"),
            ("files", "Files"),
            ("notes", "Notes"),
        ),
        "partial_template": RECORD_TABS[tab],
        "note_form": note_form if note_form is not None else PatientNoteForm(),
        "note_modal_open": note_modal_open,
    }
    if selected_appointment:
        context.update(_record_tab_context(nurse, selected_appointment))
    return context


class NurseBaseView(NurseRequiredMixin, TemplateView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        nurse = Nurse.objects.select_related("hospital").filter(user=self.request.user).first()
        context.update(
            {
                "nurse": nurse,
                "nurse_setup_required": nurse is None,
                "today": timezone.localdate(),
                "appointments": Appointment.objects.none(),
                "arrived_appointments": Appointment.objects.none(),
                "selected_appointment": None,
            }
        )
        return context


class CheckInView(NurseBaseView):
    template_name = "nurse/check_in.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["section"] = "check-in"
        if context["nurse"] is not None:
            search = self.request.GET.get("q", "").strip()
            context.update(_check_in_context(context["nurse"], search=search))
        return context


class VitalsView(NurseBaseView):
    template_name = "nurse/vitals.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["section"] = "vitals"
        if context["nurse"] is not None:
            context.update(_vitals_context(context["nurse"], self.request.GET.get("appointment")))
        return context

    def post(self, request, *args, **kwargs):
        nurse = _nurse_for_user(request.user)
        appointment_id = request.POST.get("appointment") or request.GET.get("appointment")
        if not appointment_id:
            messages.error(request, "Select an arrived appointment before recording vitals.")
            return redirect("nurse:vitals")

        appointment = _arrived_appointment_for_nurse(
            nurse,
            appointment_id,
            today=timezone.localdate(),
        )
        form = VitalSignForm(request.POST)
        if not form.is_valid():
            context = _vitals_context(nurse, appointment.pk, form)
            context["section"] = "vitals"
            return render(request, self.template_name, context, status=400)

        vital = form.save(commit=False)
        vital.appointment = appointment
        vital.recorded_by = nurse
        vital.patient = _patient_for_appointment(appointment)
        vital.save()
        appointment.status = Appointment.Status.CONFIRMED
        appointment.save(update_fields=("status",))
        messages.success(request, "Vitals saved. The patient is now in the doctor's queue.")
        remaining_arrived = _arrived_appointments(
            nurse,
            today=timezone.localdate(),
        ).exclude(pk=appointment.pk)
        if remaining_arrived.exists():
            return redirect(
                f"{reverse('nurse:vitals')}?appointment={remaining_arrived.first().pk}"
            )
        return redirect("nurse:vitals")


class RecordsView(NurseBaseView):
    template_name = "nurse/records.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["section"] = "records"
        context["tab"] = self.request.GET.get("tab", "history")
        if context["nurse"] is not None:
            context.update(
                _records_context(
                    context["nurse"],
                    self.request.GET.get("appointment"),
                    context["tab"],
                )
            )
        return context


class RecordTabPartialView(NurseRequiredMixin, View):
    def get(self, request, appointment_id, tab):
        template_name = RECORD_TABS.get(tab)
        if template_name is None:
            raise Http404("Unknown patient record tab.")

        nurse = _nurse_for_user(request.user)
        appointment = _records_appointment_for_nurse(nurse, appointment_id)
        return render(
            request,
            template_name,
            _record_tab_context(nurse, appointment),
        )


class PatientNoteCreateView(NurseRequiredMixin, View):
    def post(self, request, appointment_id):
        nurse = _nurse_for_user(request.user)
        appointment = _arrived_appointment_for_nurse(nurse, appointment_id)
        form = PatientNoteForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Please correct the note and try again.")
            return render(
                request,
                "nurse/records.html",
                _records_context(
                    nurse,
                    appointment.pk,
                    tab="notes",
                    note_form=form,
                    note_modal_open=True,
                ),
                status=400,
            )

        note = form.save(commit=False)
        note.patient = _patient_for_appointment(appointment)
        note.appointment = appointment
        note.author = nurse
        note.save()
        messages.success(request, "Patient note saved.")
        return redirect(
            f"{reverse('nurse:records')}?appointment={appointment.pk}&tab=notes"
        )


class AppointmentsView(NurseBaseView):
    template_name = "nurse/appointments.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        nurse = context["nurse"]
        today = context["today"]
        tab = self.request.GET.get("tab", "today")
        if tab not in {"today", "upcoming", "completed"}:
            tab = "today"
        context.update({"tab": tab, "section": "appointments"})
        if nurse is None:
            return context

        appointments = Appointment.objects.filter(
            _nurse_hospital_appointment_filter(nurse),
        )
        if tab == "today":
            appointments = appointments.filter(appointment_date=today)
        elif tab == "upcoming":
            appointments = appointments.filter(
                appointment_date__gt=today,
                status__in=(
                    Appointment.Status.PENDING,
                    Appointment.Status.CONFIRMED,
                    Appointment.Status.ARRIVED,
                ),
            )
        else:
            appointments = appointments.filter(status=Appointment.Status.COMPLETED)

        context.update(
            {
                "appointments": appointments.select_related(
                    "doctor",
                    "doctor__user",
                    "user",
                )
                .prefetch_related(
                    Prefetch(
                        "vitals",
                        queryset=VitalSign.objects.order_by("-created_at", "-pk")[:1],
                        to_attr="latest_vitals",
                    )
                )
                .order_by("appointment_date", "appointment_time", "pk"),
            }
        )
        return context


class CheckInAppointmentView(NurseRequiredMixin, View):
    def post(self, request, appointment_id):
        nurse = _nurse_for_user(request.user)
        today = timezone.localdate()
        with transaction.atomic():
            appointment = get_object_or_404(
                Appointment.objects.select_for_update().filter(
                    _nurse_hospital_appointment_filter(nurse)
                ),
                pk=appointment_id,
                appointment_date=today,
            )
            if appointment.status not in (
                Appointment.Status.PENDING,
                Appointment.Status.CONFIRMED,
                Appointment.Status.ACCEPTED,
            ):
                message = "This appointment cannot be checked in from its current status."
                messages.error(request, message)
                return JsonResponse({"error": message}, status=409)

            arrival_time = timezone.now()
            appointment.status = Appointment.Status.ARRIVED
            appointment.arrival_time = arrival_time
            appointment.save(update_fields=("status", "arrival_time"))

        message = f"{appointment.patient_name} has been checked in."
        messages.success(request, message)
        return JsonResponse(
            {
                "status": appointment.status,
                "status_display": appointment.get_status_display(),
                "arrival_time": timezone.localtime(arrival_time).strftime("%I:%M %p").lstrip("0"),
                "message": message,
            }
        )


class WalkInCreateView(NurseRequiredMixin, View):
    def post(self, request):
        nurse = _nurse_for_user(request.user)
        form = WalkInAppointmentForm(request.POST, request.FILES, nurse=nurse)
        if not form.is_valid():
            messages.error(request, "Please correct the walk-in details and try again.")
            return render(
                request,
                "nurse/check_in.html",
                _check_in_context(nurse, walk_in_form=form),
                status=400,
            )

        first_name, middle_name, last_name, suffix = form.patient_name_parts
        doctor = form.cleaned_data["doctor"]
        with transaction.atomic():
            Appointment.objects.create(
                user=None,
                doctor=doctor,
                doctor_name=str(doctor),
                hospital_name=doctor.hospital.name,
                specialization=doctor.specialization,
                appointment_date=timezone.localdate(),
                last_name=last_name,
                first_name=first_name,
                middle_name=middle_name,
                suffix=suffix,
                birthdate=form.cleaned_data["birthdate"],
                gender=form.cleaned_data["gender"],
                email=form.cleaned_data["email"],
                contact_number=form.cleaned_data["contact_number"],
                region=form.cleaned_data["region"],
                province=form.cleaned_data["province"],
                municipality=form.cleaned_data["municipality"],
                barangay=form.cleaned_data["barangay"],
                valid_id=form.cleaned_data["valid_id"],
                status=Appointment.Status.ARRIVED,
                arrival_time=timezone.now(),
                is_walk_in=True,
            )

        messages.success(request, "Walk-in patient checked in successfully.")
        return redirect("nurse:check_in")


class NurseDashboardRedirectView(NurseRequiredMixin, RedirectView):
    url = reverse_lazy("nurse:check_in")

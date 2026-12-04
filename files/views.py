from pathlib import Path

from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.http import FileResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from appointments.models import Appointment
from doctors.models import Prescription
from nurse.models import PatientNote, VitalSign
from .models import MedicalFile


def file_list(request):
    query = request.GET.get("q", "").strip()
    file_type = request.GET.get("type", "")
    valid_types = set(dict(MedicalFile.FILE_TYPES)) | {"VITALS", "HISTORY"}
    if file_type not in valid_types:
        file_type = ""

    records = []
    if request.user.is_authenticated:
        medical_files = MedicalFile.objects.filter(patient__user=request.user).order_by(
            "-uploaded_at"
        )
        for medical_file in medical_files:
            records.append({
                "kind": "file",
                "type": medical_file.file_type,
                "date": medical_file.uploaded_at,
                "sort_date": medical_file.uploaded_at,
                "search_text": (
                    f"{medical_file.get_file_type_display()} {medical_file.document.name}"
                ).casefold(),
                "file": medical_file,
                "download_url": reverse("files:download", args=[medical_file.pk]),
            })

        prescriptions = Prescription.objects.filter(
            appointment__user=request.user,
            status=Prescription.Status.SENT,
        ).select_related(
            "appointment",
            "doctor__user",
        )
        for prescription in prescriptions:
            medications = prescription.medications
            if not isinstance(medications, list):
                medications = []
            records.append({
                "kind": "prescription",
                "type": "PRESCRIPTION",
                "date": prescription.updated_at,
                "sort_date": prescription.updated_at,
                "search_text": " ".join((
                    prescription.diagnosis,
                    prescription.allergies,
                    prescription.instructions,
                    prescription.appointment.specialization,
                    str(medications),
                )).casefold(),
                "prescription": prescription,
                "medications": medications,
            })

        appointments = Appointment.objects.filter(
            user=request.user,
        ).select_related(
            "doctor__user",
        )
        for appointment in appointments:
            doctor_name = (
                appointment.doctor.user.get_full_name()
                or appointment.doctor.user.username
                if appointment.doctor_id
                else appointment.doctor_name
            )
            records.append({
                "kind": "history",
                "type": "HISTORY",
                "date": appointment.appointment_date,
                "sort_date": appointment.created_at,
                "search_text": " ".join((
                    appointment.patient_name,
                    appointment.specialization,
                    appointment.status,
                    appointment.reason,
                    doctor_name,
                )).casefold(),
                "appointment": appointment,
                "doctor_name": doctor_name,
            })

        vital_signs = VitalSign.objects.filter(
            appointment__user=request.user,
        ).select_related(
            "appointment",
            "recorded_by__user",
        )
        for vital in vital_signs:
            appointment = vital.appointment
            records.append({
                "kind": "vitals",
                "type": "VITALS",
                "date": vital.created_at,
                "sort_date": vital.created_at,
                "search_text": " ".join((
                    appointment.patient_name,
                    str(vital.blood_pressure),
                    str(vital.pulse_rate),
                    str(vital.temperature),
                    str(vital.oxygen),
                    vital.notes,
                )).casefold(),
                "vital": vital,
            })

        notes = PatientNote.objects.filter(
            appointment__user=request.user,
        ).select_related(
            "appointment",
            "author__user",
        )
        for note in notes:
            records.append({
                "kind": "note",
                "type": "HISTORY",
                "date": note.created_at,
                "sort_date": note.created_at,
                "search_text": " ".join((
                    note.appointment.patient_name,
                    note.text,
                    note.author.user.get_full_name(),
                    note.author.user.username,
                )).casefold(),
                "note": note,
            })

    if file_type:
        records = [record for record in records if record["type"] == file_type]
    if query:
        normalized_query = query.casefold()
        records = [
            record
            for record in records
            if normalized_query in record["search_text"]
        ]
    records.sort(key=lambda record: record["sort_date"], reverse=True)

    return render(request, "files/list.html", {
        "records": records,
        "q": query,
        "file_type": file_type,
    })


@login_required(login_url="signin:login")
def download_file(request, pk):
    medical_file = get_object_or_404(
        MedicalFile,
        pk=pk,
        patient__user=request.user,
    )
    file_handle = default_storage.open(medical_file.document.name, "rb")
    return FileResponse(
        file_handle,
        as_attachment=True,
        filename=Path(medical_file.document.name).name,
    )

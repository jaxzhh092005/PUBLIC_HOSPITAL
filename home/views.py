from django.shortcuts import redirect, render
from django.urls import reverse

from doctors.models import Doctor


def home(request):
    doctor_id = request.GET.get("doctor") or request.POST.get("doctor")
    selected_doctor = Doctor.objects.filter(pk=doctor_id).first() if doctor_id else None

    if request.method == "POST":
        request.session.pop("booking_doctor_id", None)
        request.session["appointment_type"] = request.POST.get(
            "appointment_type",
            "clinical",
        )
        step1_url = reverse("appointments:step1")
        if selected_doctor:
            step1_url = f"{step1_url}?doctor={selected_doctor.pk}"
        return redirect(step1_url)
    return render(request, "home/home.html", {"selected_doctor": selected_doctor})
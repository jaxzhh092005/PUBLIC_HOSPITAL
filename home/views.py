from django.shortcuts import redirect, render

from doctors.models import Doctor


def home(request):
    doctor_id = request.GET.get("doctor") or request.POST.get("doctor")
    selected_doctor = Doctor.objects.filter(pk=doctor_id).first() if doctor_id else None

    if request.method == "POST":
        request.session["appointment_type"] = request.POST.get(
            "appointment_type",
            "clinical",
        )
        if selected_doctor:
            return redirect("appointments:doctor", doctor_id=selected_doctor.pk)
        request.session.pop("booking_doctor_id", None)
        return redirect("appointments:step1")
    return render(request, "home/home.html", {"selected_doctor": selected_doctor})
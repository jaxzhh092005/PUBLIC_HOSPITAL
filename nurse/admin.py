from django.contrib import admin

from .models import Nurse, PatientNote, VitalSign


@admin.register(Nurse)
class NurseAdmin(admin.ModelAdmin):
    list_display = ("user", "hospital")
    list_filter = ("hospital",)
    search_fields = ("user__username", "user__first_name", "user__last_name", "hospital__name")


@admin.register(VitalSign)
class VitalSignAdmin(admin.ModelAdmin):
    list_display = (
        "patient",
        "appointment",
        "recorded_by",
        "temperature",
        "weight",
        "height",
        "blood_pressure",
        "pulse_rate",
        "oxygen",
        "created_at",
    )
    list_filter = ("created_at",)
    search_fields = ("patient__user__username", "patient__user__first_name", "patient__user__last_name")


@admin.register(PatientNote)
class PatientNoteAdmin(admin.ModelAdmin):
    list_display = ("patient", "appointment", "author", "doctor_author", "created_at")
    list_filter = ("created_at",)
    search_fields = (
        "text",
        "patient__user__username",
        "author__user__username",
        "doctor_author__user__username",
    )

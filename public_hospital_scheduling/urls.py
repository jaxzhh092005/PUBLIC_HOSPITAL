"""
URL configuration for public_hospital_scheduling project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from public_hospital_scheduling.admin_dashboard import (
    account_create,
    account_edit,
    account_list,
    advanced_admin,
    appointment_delete,
    appointment_detail,
    appointment_valid_id,
    appointment_list,
    dashboard,
    doctor_create,
    doctor_list,
    hospital_create,
    hospital_edit,
    hospital_list,
    medical_file_create,
    medical_file_download,
    medical_file_edit,
    medical_file_list,
    patient_create,
    patient_edit,
    patient_list,
    schedule_create,
    schedule_delete,
    schedule_edit,
    schedule_list,
)
from doctors.portal import (
    accept_appointment,
    doctor_dashboard,
    doctor_appointment_detail,
    doctor_appointment_valid_id,
    save_prescription,
)
from nurse.views import NurseDashboardRedirectView

urlpatterns = [
    path('HospitalSchedulingAdmin/', dashboard, name='admin-dashboard'),
    path('HospitalSchedulingAdmin/advanced/', advanced_admin, name='admin-advanced'),
    path('HospitalSchedulingAdmin/appointments/', appointment_list, name='admin-appointments'),
    path(
        'HospitalSchedulingAdmin/appointments/<int:appointment_id>/',
        appointment_detail,
        name='admin-appointment-detail',
    ),
    path(
        'HospitalSchedulingAdmin/appointments/<int:appointment_id>/delete/',
        appointment_delete,
        name='admin-appointment-delete',
    ),
    path(
        'HospitalSchedulingAdmin/appointments/<int:appointment_id>/valid-id/',
        appointment_valid_id,
        name='admin-appointment-valid-id',
    ),
    path('HospitalSchedulingAdmin/doctors/', doctor_list, name='admin-doctors'),
    path('HospitalSchedulingAdmin/doctors/add/', doctor_create, name='admin-doctor-add'),
    path('HospitalSchedulingAdmin/schedules/', schedule_list, name='admin-schedules'),
    path('HospitalSchedulingAdmin/schedules/add/', schedule_create, name='admin-schedule-add'),
    path('HospitalSchedulingAdmin/schedules/<int:schedule_id>/edit/', schedule_edit, name='admin-schedule-edit'),
    path('HospitalSchedulingAdmin/schedules/<int:schedule_id>/delete/', schedule_delete, name='admin-schedule-delete'),
    path('HospitalSchedulingAdmin/hospitals/', hospital_list, name='admin-hospitals'),
    path('HospitalSchedulingAdmin/hospitals/add/', hospital_create, name='admin-hospital-add'),
    path('HospitalSchedulingAdmin/hospitals/<int:hospital_id>/edit/', hospital_edit, name='admin-hospital-edit'),
    path('HospitalSchedulingAdmin/users/', account_list, name='admin-users'),
    path('HospitalSchedulingAdmin/users/add/', account_create, name='admin-user-add'),
    path('HospitalSchedulingAdmin/users/<int:user_id>/edit/', account_edit, name='admin-user-edit'),
    path('HospitalSchedulingAdmin/patients/', patient_list, name='admin-patients'),
    path('HospitalSchedulingAdmin/patients/add/', patient_create, name='admin-patient-add'),
    path('HospitalSchedulingAdmin/patients/<int:patient_id>/edit/', patient_edit, name='admin-patient-edit'),
    path('HospitalSchedulingAdmin/files/', medical_file_list, name='admin-files'),
    path('HospitalSchedulingAdmin/files/add/', medical_file_create, name='admin-file-add'),
    path('HospitalSchedulingAdmin/files/<int:file_id>/edit/', medical_file_edit, name='admin-file-edit'),
    path(
        'HospitalSchedulingAdmin/files/<int:file_id>/download/',
        medical_file_download,
        name='admin-file-download',
    ),
    path('HospitalSchedulingAdmin/doctor/', doctor_dashboard, name='doctor-dashboard'),
    path(
        'HospitalSchedulingAdmin/doctor/queue/<int:appointment_id>/accept/',
        accept_appointment,
        name='doctor-accept-appointment',
    ),
    path(
        'HospitalSchedulingAdmin/doctor/appointments/<int:appointment_id>/',
        doctor_appointment_detail,
        name='doctor-appointment-detail',
    ),
    path(
        'HospitalSchedulingAdmin/doctor/appointments/<int:appointment_id>/prescription/',
        save_prescription,
        name='doctor-save-prescription',
    ),
    path(
        'HospitalSchedulingAdmin/doctor/appointments/<int:appointment_id>/valid-id/',
        doctor_appointment_valid_id,
        name='doctor-appointment-valid-id',
    ),
    path('admin/', admin.site.urls),
    path('accounts/', include(('accounts.urls', 'accounts'), namespace='accounts')),
    path('accounts/', include('django.contrib.auth.urls')),
    path('signin/', include(('signin.urls', 'signin'), namespace='signin')),
    path('appointments/', include('appointments.urls')),
    path('bookings/', include('bookings.urls')),
    path('doctors/', include('doctors.urls')),
    path('files/', include('files.urls')),
    path('home/', include('home.urls')),
    path('nurse/', NurseDashboardRedirectView.as_view(), name='nurse-dashboard'),
    path('nurse/', include('nurse.urls')),
    path('patients/', include('patients.urls')),
    path("", include("page.urls")),
]
urlpatterns += static(
    settings.MEDIA_URL + 'doctor_photos/',
    document_root=settings.MEDIA_ROOT / 'doctor_photos',
)


admin.site.site_header = "Hospital Schedule Admin"
admin.site.site_title = "Hospital Schedule"
admin.site.index_title = "Manage doctors, appointments and hospitals"
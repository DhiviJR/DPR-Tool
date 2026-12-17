from django.urls import path

from . import views

urlpatterns = [
    path('access/', views.employee_access, name='employee_access'),
    path('me/', views.employee_self_service, name='employee_self_service'),
    path('leave-requests/', views.leave_requests, name='leave_requests'),
    path('attendance/', views.attendance_list, name='attendance_list'),
    path('attendance/summary/', views.attendance_summary, name='attendance_summary'),
    path('holidays/', views.holiday_calendar, name='holiday_calendar'),
    path('attendance/punch/<str:action>/', views.attendance_punch, name='attendance_punch'),
    path('', views.employee_list, name='employee_list'),
    path('new/', views.employee_create, name='employee_create'),
    path('<int:employee_id>/government-proof/', views.employee_proof_download, name='employee_proof_download'),
    path('<int:employee_id>/', views.employee_detail, name='employee_detail'),
    path('<int:employee_id>/edit/', views.employee_edit, name='employee_edit'),
    path('leave/<int:leave_id>/<str:decision>/', views.leave_review, name='leave_review'),
    path('regularization/<int:request_id>/<str:decision>/', views.regularization_review, name='regularization_review'),
]

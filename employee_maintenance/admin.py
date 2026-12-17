from django.contrib import admin

from .forms import EmployeeForm
from .models import (
    AttendanceRecord, AttendanceRegularizationRequest, Employee,
    EmployeeBankDetails, EmployeeEducation, EmployeeExperience, LeaveRecord,
)


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    form = EmployeeForm
    list_display = ('employee_code', 'first_name', 'last_name', 'department', 'designation', 'date_joined', 'is_active')
    list_filter = ('is_active', 'department', 'employment_type')
    search_fields = ('employee_code', 'first_name', 'last_name', 'email')


@admin.register(LeaveRecord)
class LeaveRecordAdmin(admin.ModelAdmin):
    list_display = ('employee', 'leave_type', 'start_date', 'end_date', 'status', 'reviewed_by')
    list_filter = ('status', 'leave_type', 'start_date')
    search_fields = ('employee__employee_code', 'employee__first_name', 'employee__last_name')


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ('employee', 'work_date', 'punched_in_at', 'punched_out_at')
    list_filter = ('work_date',)
    search_fields = ('employee__employee_code', 'employee__first_name', 'employee__last_name')
    readonly_fields = ('created_at',)


@admin.register(AttendanceRegularizationRequest)
class AttendanceRegularizationRequestAdmin(admin.ModelAdmin):
    list_display = ('employee', 'work_date', 'punched_in_time', 'punched_out_time', 'status', 'requested_by', 'reviewed_by')
    list_filter = ('status', 'work_date')
    search_fields = ('employee__employee_code', 'employee__first_name', 'employee__last_name', 'reason')
    readonly_fields = ('created_at', 'reviewed_at')


@admin.register(EmployeeExperience)
class EmployeeExperienceAdmin(admin.ModelAdmin):
    list_display = ('employee', 'company_name', 'designation', 'start_date', 'end_date', 'years_worked')
    search_fields = ('employee__employee_code', 'employee__first_name', 'employee__last_name', 'company_name')


@admin.register(EmployeeEducation)
class EmployeeEducationAdmin(admin.ModelAdmin):
    list_display = ('employee', 'course', 'institution', 'year_of_passing', 'marks')
    search_fields = ('employee__employee_code', 'employee__first_name', 'employee__last_name', 'course', 'institution')


@admin.register(EmployeeBankDetails)
class EmployeeBankDetailsAdmin(admin.ModelAdmin):
    list_display = ('employee', 'bank_name', 'ifsc_code', 'branch_name')
    search_fields = ('employee__employee_code', 'employee__first_name', 'employee__last_name', 'bank_name')

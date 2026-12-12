from django.contrib import admin

from .models import AttendanceRecord, Employee, LeaveRecord


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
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

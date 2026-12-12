from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import role_required
from accounts.models import CustomUser, UserProfile
from .forms import EmployeeCreateForm, EmployeeForm, LeaveRecordForm
from .models import AttendanceRecord, Employee, LeaveRecord


def _weekdays_in_range(start, end):
    if end < start:
        return 0
    return sum(1 for offset in range((end - start).days + 1) if (start.weekday() + offset) % 7 < 5)


def employee_access(request):
    if request.user.is_authenticated and request.user.is_employee:
        return redirect('employee_self_service')
    return render(request, 'employee_maintenance/access.html', {
        'is_admin': request.user.is_authenticated and request.user.is_admin,
    })


@login_required
@role_required('ADMIN')
def employee_list(request):
    query = request.GET.get('q', '').strip()
    status = request.GET.get('status', 'active')
    employees = Employee.objects.all()
    if status == 'active':
        employees = employees.filter(is_active=True)
    elif status == 'inactive':
        employees = employees.filter(is_active=False)
    if query:
        employees = employees.filter(
            Q(employee_code__icontains=query) | Q(first_name__icontains=query) |
            Q(last_name__icontains=query) | Q(department__icontains=query) |
            Q(designation__icontains=query) | Q(email__icontains=query)
        )

    today = timezone.localdate()
    year_start = date(today.year, 1, 1)
    year_end = date(today.year, 12, 31)
    approved_days = sum(
        _weekdays_in_range(max(leave.start_date, year_start), min(leave.end_date, year_end))
        for leave in LeaveRecord.objects.filter(
            status='APPROVED', start_date__lte=year_end, end_date__gte=year_start
        )
    )
    context = {
        'employees': employees,
        'query': query,
        'status': status,
        'active_count': Employee.objects.filter(is_active=True).count(),
        'pending_count': LeaveRecord.objects.filter(status='PENDING').count(),
        'approved_days': approved_days,
        'year_start': year_start,
    }
    return render(request, 'employee_maintenance/employee_list.html', context)


@login_required
@role_required('ADMIN')
def leave_requests(request):
    pending_requests = LeaveRecord.objects.filter(status='PENDING').select_related('employee')
    return render(request, 'employee_maintenance/leave_requests.html', {
        'pending_requests': pending_requests,
        'pending_count': pending_requests.count(),
    })


@login_required
@role_required('ADMIN')
def attendance_list(request):
    selected_date = request.GET.get('date', '').strip()
    records = AttendanceRecord.objects.select_related('employee')
    if selected_date:
        try:
            selected_date = date.fromisoformat(selected_date)
            records = records.filter(work_date=selected_date)
        except ValueError:
            selected_date = timezone.localdate()
            records = records.filter(work_date=selected_date)
    else:
        selected_date = timezone.localdate()
        records = records.filter(work_date=selected_date)
    query = request.GET.get('q', '').strip()
    if query:
        records = records.filter(
            Q(employee__employee_code__icontains=query)
            | Q(employee__first_name__icontains=query)
            | Q(employee__last_name__icontains=query)
        )
    return render(request, 'employee_maintenance/attendance_list.html', {
        'attendance_records': records,
        'selected_date': selected_date,
        'query': query,
    })


@login_required
@role_required('ADMIN')
def employee_create(request):
    form = EmployeeCreateForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                employee = form.save(commit=False)
                employee.save()
                if CustomUser.objects.filter(username=employee.employee_code).exists():
                    raise IntegrityError('The generated employee ID is already used as a login username.')
                user = CustomUser.objects.create_user(
                    username=employee.employee_code,
                    password=form.cleaned_data['password'],
                    first_name=employee.first_name,
                    last_name=employee.last_name,
                    email=employee.email,
                    user_type='user',
                )
                user.profile.role = UserProfile.ROLE_EMPLOYEE
                user.profile.save(update_fields=['role'])
                employee.user = user
                employee.save(update_fields=['user', 'updated_at'])
        except IntegrityError:
            form.add_error(None, 'The employee login could not be created because the generated employee ID is already in use. Please try again.')
        else:
            messages.success(request, f'{employee.full_name} and their employee login were created. Employee ID: {employee.employee_code}.')
            return redirect('employee_detail', employee_id=employee.pk)
    return render(request, 'employee_maintenance/employee_form.html', {'form': form, 'title': 'Add employee'})


@login_required
@role_required('ADMIN', 'EMPLOYEE')
def employee_detail(request, employee_id):
    employee = get_object_or_404(Employee, pk=employee_id)
    can_manage = request.user.is_superuser or request.user.role == 'ADMIN'
    if not can_manage and (employee.user_id != request.user.pk or not employee.is_active):
        return render(request, '403.html', {
            'required_roles': ['ADMIN'] if employee.user_id != request.user.pk else ['ACTIVE EMPLOYEE'],
            'user_role': request.user.role,
        }, status=403)
    leave_form = LeaveRecordForm(request.POST or None, instance=LeaveRecord(employee=employee))
    can_request_leave = can_manage or employee.is_active
    if request.method == 'POST' and can_request_leave and leave_form.is_valid():
        leave = leave_form.save(commit=False)
        leave.employee = employee
        leave.save()
        messages.success(request, 'Leave record added as pending for review.')
        return redirect('employee_detail', employee_id=employee.pk)
    approved_days = sum(
        _weekdays_in_range(max(leave.start_date, date(timezone.localdate().year, 1, 1)),
                           min(leave.end_date, date(timezone.localdate().year, 12, 31)))
        for leave in employee.leave_records.filter(
            status='APPROVED',
            start_date__lte=date(timezone.localdate().year, 12, 31),
            end_date__gte=date(timezone.localdate().year, 1, 1),
        )
    )
    calendar_leaves = [
        {
            'start': leave.start_date.isoformat(),
            'end': leave.end_date.isoformat(),
            'status': leave.status.lower(),
            'type': leave.get_leave_type_display(),
        }
        for leave in employee.leave_records.all()
    ]
    today = timezone.localdate()
    today_attendance = employee.attendance_records.filter(work_date=today).first()
    open_attendance = employee.attendance_records.filter(punched_out_at__isnull=True).order_by('-punched_in_at').first()
    recent_attendance = employee.attendance_records.all()[:10]
    return render(request, 'employee_maintenance/employee_detail.html', {
        'employee': employee,
        'leave_form': leave_form,
        'leave_records': employee.leave_records.select_related('reviewed_by').all(),
        'approved_days': approved_days,
        'pending_count': employee.leave_records.filter(status='PENDING').count(),
        'current_year': timezone.localdate().year,
        'can_manage': can_manage,
        'can_request_leave': can_request_leave,
        'calendar_leaves': calendar_leaves,
        'today_attendance': today_attendance,
        'open_attendance': open_attendance,
        'recent_attendance': recent_attendance,
        'today': today,
        'can_punch': not can_manage and employee.is_active,
    })


@login_required
@role_required('EMPLOYEE')
def employee_self_service(request):
    try:
        employee = request.user.employee_record
    except Employee.DoesNotExist:
        return render(request, 'employee_maintenance/account_unlinked.html')
    if not employee.is_active:
        return render(request, 'employee_maintenance/account_unlinked.html', {'inactive_employee': True})
    return redirect('employee_detail', employee_id=employee.pk)


@login_required
@role_required('EMPLOYEE')
def attendance_punch(request, action):
    if request.method != 'POST' or action not in ['in', 'out']:
        return redirect('employee_self_service')
    try:
        employee = request.user.employee_record
    except Employee.DoesNotExist:
        messages.error(request, 'Your login is not linked to an employee record.')
        return redirect('employee_self_service')
    if not employee.is_active:
        messages.error(request, 'Punching is disabled for inactive employee records.')
        return redirect('employee_self_service')

    now = timezone.now()
    open_record = employee.attendance_records.filter(punched_out_at__isnull=True).order_by('-punched_in_at').first()
    if action == 'in':
        today = timezone.localdate(now)
        if open_record:
            messages.warning(request, 'You already have an open punch. Punch out before starting another shift.')
        elif employee.attendance_records.filter(work_date=today).exists():
            messages.info(request, 'You have already punched in and out today.')
        else:
            try:
                with transaction.atomic():
                    AttendanceRecord.objects.create(employee=employee, work_date=today, punched_in_at=now)
                messages.success(request, 'Punch in recorded at {}.'.format(timezone.localtime(now).strftime('%I:%M %p')))
            except IntegrityError:
                messages.info(request, 'Your punch in was already recorded. Refresh the page to see the latest status.')
    elif not open_record:
        messages.error(request, 'There is no open punch to close.')
    else:
        updated = AttendanceRecord.objects.filter(pk=open_record.pk, punched_out_at__isnull=True).update(punched_out_at=now)
        if updated:
            messages.success(request, 'Punch out recorded at {}.'.format(timezone.localtime(now).strftime('%I:%M %p')))
        else:
            messages.info(request, 'Your punch out was already recorded. Refresh the page to see the latest status.')
    return redirect('employee_self_service')


@login_required
@role_required('ADMIN')
def employee_edit(request, employee_id):
    employee = get_object_or_404(Employee, pk=employee_id)
    form = EmployeeForm(request.POST or None, instance=employee)
    if request.method == 'POST' and form.is_valid():
        employee = form.save()
        messages.success(request, f'{employee.full_name}’s record was updated.')
        return redirect('employee_detail', employee_id=employee.pk)
    return render(request, 'employee_maintenance/employee_form.html', {
        'form': form, 'employee': employee, 'title': 'Edit employee',
    })


@login_required
@role_required('ADMIN')
def leave_review(request, leave_id, decision):
    if request.method != 'POST' or decision not in ['approve', 'reject']:
        return redirect('employee_list')
    leave = get_object_or_404(LeaveRecord, pk=leave_id)
    return_to_queue = request.POST.get('return_to') == 'queue'
    if leave.status != 'PENDING':
        messages.info(request, 'This leave request has already been reviewed.')
    else:
        leave.status = 'APPROVED' if decision == 'approve' else 'REJECTED'
        leave.reviewed_by = request.user
        try:
            leave.full_clean()
            leave.save()
            messages.success(request, f'Leave request {leave.get_status_display().lower()}.')
        except ValidationError as exc:
            messages.error(request, 'Leave could not be approved: ' + ' '.join(exc.messages))
    if return_to_queue:
        return redirect('leave_requests')
    return redirect('employee_detail', employee_id=leave.employee_id)

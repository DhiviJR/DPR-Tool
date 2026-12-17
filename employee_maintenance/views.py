from datetime import date, datetime
from io import BytesIO
from math import floor
import mimetypes
from pathlib import Path
from calendar import monthrange

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import role_required
from accounts.models import CustomUser, UserProfile
from .forms import (
    AttendanceRegularizationForm, EmployeeBankDetailsForm, EmployeeCreateForm,
    EmployeeEducationFormSet, EmployeeExperienceFormSet, EmployeeForm, HolidayForm, LeaveRecordForm,
)
from .models import (
    AttendanceRecord, AttendanceRegularizationRequest, Employee,
    EmployeeBankDetails, LeaveRecord,
    Holiday,
)


MAX_MONTHLY_REGULARIZATIONS = 4
ANNUAL_LEAVE_ENTITLEMENTS = {'CASUAL': 7, 'SICK': 9, 'ANNUAL': 12}


def _employee_leave_balances(employee, year):
    months_eligible = max(0, 12 - employee.date_joined.month + 1) if employee.date_joined.year == year else (12 if employee.date_joined.year < year else 0)
    result = []
    type_labels = {'CASUAL': 'Casual leave (CL)', 'SICK': 'Sick leave (SL)', 'ANNUAL': 'Privilege leave (PL)'}
    for leave_type, yearly_entitlement in ANNUAL_LEAVE_ENTITLEMENTS.items():
        accrued = yearly_entitlement * months_eligible / 12
        allotted = floor(accrued * 2 + 0.5) / 2
        used = sum(
            _weekdays_in_range(max(leave.start_date, date(year, 1, 1)), min(leave.end_date, date(year, 12, 31)))
            for leave in employee.leave_records.filter(
                leave_type=leave_type, status='APPROVED',
                start_date__lte=date(year, 12, 31), end_date__gte=date(year, 1, 1),
            )
        )
        result.append({
            'label': type_labels[leave_type], 'entitled': allotted,
            'used': used, 'remaining': max(0, allotted - used),
        })
    return result


def _weekdays_in_range(start, end):
    if end < start:
        return 0
    holiday_dates = set(Holiday.objects.filter(day__range=(start, end)).values_list('day', flat=True))
    return sum(
        1 for offset in range((end - start).days + 1)
        if (start.weekday() + offset) % 7 < 5 and date.fromordinal(start.toordinal() + offset) not in holiday_dates
    )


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
        'current_year': today.year,
    }
    return render(request, 'employee_maintenance/employee_list.html', context)


@login_required
@role_required('ADMIN')
def holiday_calendar(request):
    form = HolidayForm(request.POST or None)
    if request.method == 'POST' and 'delete_holiday' in request.POST:
        holiday = get_object_or_404(Holiday, pk=request.POST.get('delete_holiday'))
        holiday.delete()
        messages.success(request, f'{holiday.name} was removed from the holiday calendar.')
        return redirect('holiday_calendar')
    if request.method == 'POST' and form.is_valid():
        holiday = form.save()
        messages.success(request, f'{holiday.name} was added to the holiday calendar.')
        return redirect('holiday_calendar')
    year = request.GET.get('year', timezone.localdate().year)
    try:
        year = int(year)
    except (TypeError, ValueError):
        year = timezone.localdate().year
    return render(request, 'employee_maintenance/holiday_calendar.html', {
        'holidays': Holiday.objects.filter(day__year=year), 'year': year,
        'form': form,
    })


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
def attendance_summary(request):
    month_value = request.GET.get('month', '')
    try:
        year, month = (int(part) for part in month_value.split('-', 1))
        if year < 1 or year > 9999 or month < 1 or month > 12:
            raise ValueError
    except (TypeError, ValueError):
        today = timezone.localdate()
        year, month = today.year, today.month

    period_start = date(year, month, 1)
    period_end = date(year, month, monthrange(year, month)[1])
    employee_rows = list(Employee.objects.filter(
        date_joined__lte=period_end,
    ).filter(Q(date_left__isnull=True) | Q(date_left__gte=period_start)))
    employee_ids = [employee.pk for employee in employee_rows]
    summary = {employee_id: {'present': 0, 'paid_leave': 0, 'unpaid_leave': 0}
               for employee_id in employee_ids}
    for employee_id, count in AttendanceRecord.objects.filter(
        employee_id__in=employee_ids, work_date__range=(period_start, period_end),
    ).values('employee_id').annotate(total=Count('pk')).values_list('employee_id', 'total'):
        summary[employee_id]['present'] = count

    approved_leaves = LeaveRecord.objects.filter(
        employee_id__in=employee_ids,
        status='APPROVED',
        start_date__lte=period_end,
        end_date__gte=period_start,
    )
    for leave in approved_leaves:
        days = _weekdays_in_range(max(leave.start_date, period_start), min(leave.end_date, period_end))
        if leave.leave_type == 'UNPAID':
            summary[leave.employee_id]['unpaid_leave'] += days
        elif leave.leave_type in ('ANNUAL', 'SICK', 'CASUAL'):
            summary[leave.employee_id]['paid_leave'] += days

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Attendance Summary'
    sheet.append(['Employee Name', 'No. of Present', 'No. of Paid Leave', 'No. of Unpaid Leave', 'No. of To Be Paid'])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='273A78')
        cell.alignment = Alignment(horizontal='center')
    for employee in employee_rows:
        row = summary[employee.pk]
        paid_days = row['present'] + row['paid_leave']
        sheet.append([employee.full_name, row['present'], row['paid_leave'], row['unpaid_leave'], paid_days])
    sheet.freeze_panes = 'A2'
    sheet.auto_filter.ref = sheet.dimensions
    for column, width in {'A': 30, 'B': 18, 'C': 21, 'D': 23, 'E': 22}.items():
        sheet.column_dimensions[column].width = width

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="attendance-summary-{year}-{month:02d}.xlsx"'
    output = BytesIO()
    workbook.save(output)
    response.write(output.getvalue())
    return response


@login_required
@role_required('ADMIN')
def employee_create(request):
    employee = Employee()
    form = EmployeeCreateForm(request.POST or None, request.FILES or None, instance=employee)
    experience_formset = EmployeeExperienceFormSet(request.POST or None, instance=employee, prefix='experience')
    education_formset = EmployeeEducationFormSet(request.POST or None, instance=employee, prefix='education')
    bank_form = EmployeeBankDetailsForm(request.POST or None, instance=EmployeeBankDetails(employee=employee))
    profile_forms_valid = experience_formset.is_valid() and education_formset.is_valid() and bank_form.is_valid()
    if request.method == 'POST' and form.is_valid() and profile_forms_valid:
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
                experience_formset.instance = employee
                education_formset.instance = employee
                experience_formset.save()
                education_formset.save()
                if bank_form.has_changed():
                    bank_details = bank_form.save(commit=False)
                    bank_details.employee = employee
                    bank_details.save()
        except IntegrityError:
            form.add_error(None, 'The employee login could not be created because the generated employee ID is already in use. Please try again.')
        else:
            messages.success(request, f'{employee.full_name} and their employee login were created. Employee ID: {employee.employee_code}.')
            return redirect('employee_detail', employee_id=employee.pk)
    return render(request, 'employee_maintenance/employee_form.html', {
        'form': form, 'experience_formset': experience_formset,
        'education_formset': education_formset, 'bank_form': bank_form,
        'title': 'Add employee',
    })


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
    regularization_post = request.method == 'POST' and request.POST.get('form_type') == 'regularization'
    leave_form = LeaveRecordForm(
        request.POST if request.method == 'POST' and not regularization_post else None,
        instance=LeaveRecord(employee=employee),
    )
    regularization_form = AttendanceRegularizationForm(
        request.POST if regularization_post else None, employee=employee,
    )
    can_request_leave = can_manage or employee.is_active
    if request.method == 'POST' and can_request_leave and leave_form.is_valid():
        leave = leave_form.save(commit=False)
        leave.employee = employee
        leave.save()
        messages.success(request, 'Leave record added as pending for review.')
        return redirect('employee_detail', employee_id=employee.pk)
    if regularization_post and not can_manage and employee.is_active and regularization_form.is_valid():
        work_date = regularization_form.cleaned_data['work_date']
        period_start = work_date.replace(day=1)
        period_end = date(
            work_date.year + (1 if work_date.month == 12 else 0),
            1 if work_date.month == 12 else work_date.month + 1,
            1,
        )
        with transaction.atomic():
            Employee.objects.select_for_update().get(pk=employee.pk)
            used_count = AttendanceRegularizationRequest.objects.filter(
                employee=employee,
                work_date__gte=period_start,
                work_date__lt=period_end,
                status__in=['PENDING', 'APPROVED'],
            ).count()
            duplicate_regularization = AttendanceRegularizationRequest.objects.filter(
                employee=employee, work_date=work_date, status__in=['PENDING', 'APPROVED'],
            ).exists()
            existing_attendance = AttendanceRecord.objects.filter(employee=employee, work_date=work_date).exists()
            if duplicate_regularization or existing_attendance:
                messages.error(request, 'A regularization request or attendance record already exists for this date.')
            elif used_count >= MAX_MONTHLY_REGULARIZATIONS:
                reason = regularization_form.cleaned_data['reason'].strip()
                leave = LeaveRecord(
                    employee=employee,
                    leave_type='ANNUAL',
                    start_date=work_date,
                    end_date=work_date,
                    reason=('Regularization limit reached. ' + reason)[:500],
                    status='PENDING',
                )
                try:
                    leave.full_clean()
                    leave.save()
                    messages.warning(request, 'You have used all 4 regularizations this month. This date was sent as a pending Annual leave request.')
                except ValidationError as exc:
                    messages.error(request, 'This date could not be converted to leave: ' + ' '.join(exc.messages))
            else:
                regularization = regularization_form.save(commit=False)
                regularization.employee = employee
                regularization.requested_by = request.user
                regularization.save()
                messages.success(request, f'Regularization request sent. {MAX_MONTHLY_REGULARIZATIONS - used_count - 1} regularizations remain this month.')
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
    calendar_leaves.extend(
        {
            'start': request_row.work_date.isoformat(),
            'end': request_row.work_date.isoformat(),
            'status': 'pending',
            'type': 'Regularization review',
        }
        for request_row in employee.regularization_requests.filter(status='PENDING')
    )
    calendar_attendance = [
        {'date': record.work_date.isoformat()}
        for record in employee.attendance_records.filter(work_date__lte=timezone.localdate())
    ]
    calendar_holidays = [
        {'date': holiday.day.isoformat(), 'name': holiday.name}
        for holiday in Holiday.objects.all()
    ]
    today_attendance = employee.attendance_records.filter(work_date=timezone.localdate()).first()
    spent_today = '--:--'
    if today_attendance:
        elapsed_seconds = max(0, int(((today_attendance.punched_out_at or timezone.now()) - today_attendance.punched_in_at).total_seconds()))
        elapsed_hours, elapsed_minutes = divmod(elapsed_seconds // 60, 60)
        spent_today = f'{elapsed_hours:02d}:{elapsed_minutes:02d}'
    recent_attendance = employee.attendance_records.all()[:10]
    return render(request, 'employee_maintenance/employee_detail.html', {
        'employee': employee,
        'leave_form': leave_form,
        'leave_records': employee.leave_records.select_related('reviewed_by').all(),
        'approved_days': approved_days,
        'leave_balances': _employee_leave_balances(employee, timezone.localdate().year),
        'pending_count': employee.leave_records.filter(status='PENDING').count(),
        'current_year': timezone.localdate().year,
        'can_manage': can_manage,
        'can_request_leave': can_request_leave,
        'calendar_leaves': calendar_leaves,
        'calendar_attendance': calendar_attendance,
        'calendar_holidays': calendar_holidays,
        'company_holidays': Holiday.objects.filter(day__year=timezone.localdate().year),
        'regularization_form': regularization_form,
        'monthly_regularization_count': employee.regularization_requests.filter(
            work_date__year=timezone.localdate().year,
            work_date__month=timezone.localdate().month,
            status__in=['PENDING', 'APPROVED'],
        ).count(),
        'monthly_regularization_limit': MAX_MONTHLY_REGULARIZATIONS,
        'pending_regularizations': employee.regularization_requests.filter(status='PENDING').select_related('requested_by'),
        'spent_today': spent_today,
        'recent_attendance': recent_attendance,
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
    form = EmployeeForm(request.POST or None, request.FILES or None, instance=employee)
    experience_formset = EmployeeExperienceFormSet(request.POST or None, instance=employee, prefix='experience')
    education_formset = EmployeeEducationFormSet(request.POST or None, instance=employee, prefix='education')
    try:
        bank_instance = employee.bank_details
    except EmployeeBankDetails.DoesNotExist:
        bank_instance = EmployeeBankDetails(employee=employee)
    bank_form = EmployeeBankDetailsForm(request.POST or None, instance=bank_instance)
    profile_forms_valid = experience_formset.is_valid() and education_formset.is_valid() and bank_form.is_valid()
    if request.method == 'POST' and form.is_valid() and profile_forms_valid:
        with transaction.atomic():
            employee = form.save()
            experience_formset.instance = employee
            education_formset.instance = employee
            experience_formset.save()
            education_formset.save()
            if bank_form.has_changed():
                bank_details = bank_form.save(commit=False)
                bank_details.employee = employee
                bank_details.save()
        messages.success(request, f'{employee.full_name}’s record was updated.')
        return redirect('employee_detail', employee_id=employee.pk)
    return render(request, 'employee_maintenance/employee_form.html', {
        'form': form, 'employee': employee, 'title': 'Edit employee',
        'experience_formset': experience_formset, 'education_formset': education_formset,
        'bank_form': bank_form,
    })


@login_required
@role_required('ADMIN', 'EMPLOYEE')
def employee_proof_download(request, employee_id):
    employee = get_object_or_404(Employee, pk=employee_id)
    can_manage = request.user.is_superuser or request.user.role == 'ADMIN'
    if not can_manage and employee.user_id != request.user.pk:
        raise PermissionDenied
    if not employee.government_proof_image:
        raise Http404
    proof_name = Path(employee.government_proof_image.name).name
    content_type = mimetypes.guess_type(proof_name)[0] or 'application/octet-stream'
    response = FileResponse(employee.government_proof_image.open('rb'), as_attachment=True, filename=proof_name, content_type=content_type)
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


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


@login_required
@role_required('ADMIN')
def regularization_review(request, request_id, decision):
    if request.method != 'POST' or decision not in ['approve', 'reject']:
        return redirect('employee_list')
    regularization = get_object_or_404(AttendanceRegularizationRequest, pk=request_id)
    if regularization.status != 'PENDING':
        messages.info(request, 'This regularization request has already been reviewed.')
        return redirect('employee_detail', employee_id=regularization.employee_id)

    if decision == 'approve':
        punch_in = timezone.make_aware(
            datetime.combine(regularization.work_date, regularization.punched_in_time),
            timezone.get_current_timezone(),
        )
        punch_out = timezone.make_aware(
            datetime.combine(regularization.work_date, regularization.punched_out_time),
            timezone.get_current_timezone(),
        )
        attendance = AttendanceRecord(
            employee=regularization.employee,
            work_date=regularization.work_date,
            punched_in_at=punch_in,
            punched_out_at=punch_out,
        )
        try:
            with transaction.atomic():
                regularization = AttendanceRegularizationRequest.objects.select_for_update().get(pk=request_id)
                if regularization.status != 'PENDING':
                    messages.info(request, 'This regularization request has already been reviewed.')
                elif AttendanceRecord.objects.filter(employee=regularization.employee, work_date=regularization.work_date).exists():
                    messages.error(request, 'Attendance already exists for this date; the request could not be approved.')
                elif LeaveRecord.objects.filter(
                    employee=regularization.employee,
                    status__in=['PENDING', 'APPROVED'],
                    start_date__lte=regularization.work_date,
                    end_date__gte=regularization.work_date,
                ).exists():
                    messages.error(request, 'A pending or approved leave covers this date; the request could not be approved.')
                else:
                    attendance.full_clean()
                    attendance.save()
                    regularization.status = 'APPROVED'
                    regularization.reviewed_by = request.user
                    regularization.reviewed_at = timezone.now()
                    regularization.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])
                    messages.success(request, 'Regularization approved and attendance recorded.')
        except (ValidationError, IntegrityError) as exc:
            messages.error(request, 'Regularization could not be approved: ' + (' '.join(exc.messages) if isinstance(exc, ValidationError) else 'attendance was already recorded.'))
    else:
        regularization.status = 'REJECTED'
        regularization.reviewed_by = request.user
        regularization.reviewed_at = timezone.now()
        regularization.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])
        messages.success(request, 'Regularization request rejected.')
    return redirect('employee_detail', employee_id=regularization.employee_id)

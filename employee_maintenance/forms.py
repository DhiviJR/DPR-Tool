from django import forms
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password
from django.db.models import Q
from django.forms import inlineformset_factory
from django.utils import timezone
import re

from accounts.models import CustomUser, UserProfile
from .models import (
    AttendanceRecord, AttendanceRegularizationRequest, Employee,
    EmployeeBankDetails, EmployeeEducation, EmployeeExperience, Holiday, LeaveRecord,
)


class HolidayForm(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ['day', 'name']
        widgets = {
            'day': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Republic Day'}),
        }
        labels = {'day': 'Holiday date', 'name': 'Holiday name'}


class EmployeeForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'user' in self.fields:
            available_accounts = CustomUser.objects.filter(
                profile__role=UserProfile.ROLE_EMPLOYEE,
                is_active=True,
            ).filter(Q(employee_record__isnull=True) | Q(pk=self.instance.user_id))
            self.fields['user'].queryset = available_accounts
            self.fields['user'].required = False
            self.fields['user'].label = 'Employee login account'
            self.fields['user'].help_text = 'The linked account can access only this employee’s page and leave requests.'
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-check-input' if isinstance(field.widget, forms.CheckboxInput) else 'form-control'
        self.fields['employment_type'].widget.attrs['class'] = 'form-select'
        self.fields['blood_group'].widget.attrs['class'] = 'form-select'
        self.fields['phone'].widget.attrs.update({
            'type': 'tel', 'inputmode': 'numeric', 'maxlength': '10',
            'minlength': '10', 'pattern': '[0-9]{10}', 'placeholder': '10-digit phone number',
        })
        self.fields['government_proof_image'].widget = forms.FileInput(attrs={'accept': 'image/*'})
        self.fields['government_proof_image'].widget.attrs.update({'accept': 'image/*'})
        self.fields['government_proof_image'].help_text = 'Upload a clear image file, up to 5 MB.'
        if 'user' in self.fields:
            self.fields['user'].widget.attrs['class'] = 'form-select'

    class Meta:
        model = Employee
        fields = [
            'first_name', 'last_name', 'email', 'phone', 'blood_group', 'government_proof_image',
            'department', 'designation', 'employment_type', 'date_joined',
            'date_left', 'is_active', 'notes', 'user',
        ]
        widgets = {
            'date_joined': forms.DateInput(attrs={'type': 'date'}),
            'date_left': forms.DateInput(attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('is_active') and cleaned.get('date_left'):
            self.add_error('date_left', 'Clear the last working day for an active employee.')
        if cleaned.get('date_left') and cleaned.get('date_joined') and cleaned['date_left'] < cleaned['date_joined']:
            self.add_error('date_left', 'Last working day cannot be before the joining date.')
        if cleaned.get('date_joined') and cleaned['date_joined'] > timezone.localdate():
            self.add_error('date_joined', 'Joining date cannot be in the future.')
        return cleaned

    def clean_government_proof_image(self):
        image = self.cleaned_data.get('government_proof_image')
        upload = self.files.get(self.add_prefix('government_proof_image'))
        if upload and upload.size > 5 * 1024 * 1024:
            raise ValidationError('Government proof image must be 5 MB or smaller.')
        return image


class EmployeeCreateForm(EmployeeForm):
    password = forms.CharField(
        label='Employee login password',
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
        help_text='This creates the employee login. The generated employee ID will be their username.',
    )
    password_confirm = forms.CharField(
        label='Confirm password',
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
    )

    class Meta(EmployeeForm.Meta):
        fields = [
            'first_name', 'last_name', 'email', 'phone', 'blood_group', 'government_proof_image', 'department',
            'designation', 'employment_type', 'date_joined', 'notes',
        ]

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get('password')
        confirmation = cleaned.get('password_confirm')
        if password and confirmation and password != confirmation:
            self.add_error('password_confirm', 'The passwords do not match.')
        if password:
            try:
                validate_password(password, user=CustomUser(
                    username='',
                    first_name=cleaned.get('first_name', ''),
                    last_name=cleaned.get('last_name', ''),
                    email=cleaned.get('email', ''),
                ))
            except ValidationError as exc:
                self.add_error('password', exc)
        return cleaned

class EmployeeExperienceForm(forms.ModelForm):
    class Meta:
        model = EmployeeExperience
        fields = ['company_name', 'designation', 'years_worked', 'start_date', 'end_date', 'responsibilities']
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'end_date': forms.DateInput(attrs={'type': 'date'}),
            'years_worked': forms.NumberInput(attrs={'min': '0', 'max': '100', 'step': '0.01', 'placeholder': 'e.g. 2.5'}),
            'responsibilities': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean(self):
        cleaned = super().clean()
        row_has_data = any(cleaned.get(name) for name in self.fields)
        if row_has_data:
            for field_name, label in (
                ('company_name', 'Company name'),
                ('years_worked', 'Number of years'),
                ('start_date', 'Start date'),
                ('end_date', 'End date'),
            ):
                if not cleaned.get(field_name) and not self.data.get(self.add_prefix(field_name)):
                    self.add_error(field_name, f'{label} is required for an experience row.')
            years = cleaned.get('years_worked')
            if years is not None and years > 100:
                self.add_error('years_worked', 'Years worked cannot exceed 100.')
        return cleaned


class EmployeeEducationForm(forms.ModelForm):
    class Meta:
        model = EmployeeEducation
        fields = ['course', 'institution', 'start_year', 'end_year', 'year_of_passing', 'marks']
        widgets = {
            'start_year': forms.NumberInput(attrs={'min': '1900', 'max': '2100', 'placeholder': 'Start year'}),
            'end_year': forms.NumberInput(attrs={'min': '1900', 'max': '2100', 'placeholder': 'End year'}),
            'year_of_passing': forms.NumberInput(attrs={'min': '1900', 'max': '2100', 'placeholder': 'Passing year'}),
            'marks': forms.TextInput(attrs={'placeholder': 'e.g. 85% or 8.5 CGPA'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean(self):
        cleaned = super().clean()
        row_has_data = any(cleaned.get(name) for name in self.fields)
        if row_has_data:
            if not cleaned.get('institution') and not self.data.get(self.add_prefix('institution')):
                self.add_error('institution', 'Institution is required for an education row.')
            if not cleaned.get('year_of_passing') and not self.data.get(self.add_prefix('year_of_passing')):
                self.add_error('year_of_passing', 'Passing year is required for an education row.')
        current_year = timezone.localdate().year
        for field_name in ('start_year', 'end_year', 'year_of_passing'):
            value = cleaned.get(field_name)
            if value is not None and not 1900 <= value <= current_year + 10:
                self.add_error(field_name, f'Enter a year between 1900 and {current_year + 10}.')
        return cleaned


EmployeeExperienceFormSet = inlineformset_factory(
    Employee, EmployeeExperience, form=EmployeeExperienceForm, extra=1, can_delete=True,
)
EmployeeEducationFormSet = inlineformset_factory(
    Employee, EmployeeEducation, form=EmployeeEducationForm, extra=1, can_delete=True,
)


class EmployeeBankDetailsForm(forms.ModelForm):
    class Meta:
        model = EmployeeBankDetails
        fields = ['account_holder_name', 'account_number', 'bank_name', 'ifsc_code', 'cif_number', 'branch_name']
        widgets = {
            'account_number': forms.TextInput(attrs={'autocomplete': 'off'}),
            'ifsc_code': forms.TextInput(attrs={'maxlength': 20, 'style': 'text-transform:uppercase'}),
            'cif_number': forms.TextInput(attrs={'autocomplete': 'off'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean_ifsc_code(self):
        return self.cleaned_data['ifsc_code'].strip().upper()

    def clean(self):
        cleaned = super().clean()
        account_number = (cleaned.get('account_number') or '').strip()
        bank_name = (cleaned.get('bank_name') or '').strip()
        ifsc_code = (cleaned.get('ifsc_code') or '').strip().upper()
        branch_name = (cleaned.get('branch_name') or '').strip()
        cif_number = (cleaned.get('cif_number') or '').strip()
        has_bank_details = any((account_number, bank_name, ifsc_code, branch_name, cif_number, cleaned.get('account_holder_name')))
        if has_bank_details:
            for field, value, label in (
                ('account_number', account_number, 'Account number'),
                ('bank_name', bank_name, 'Bank name'),
                ('ifsc_code', ifsc_code, 'IFSC number'),
                ('branch_name', branch_name, 'Branch name'),
            ):
                if not value:
                    self.add_error(field, f'{label} is required when adding bank details.')
        if account_number and not re.fullmatch(r'\d{6,20}', account_number):
            self.add_error('account_number', 'Enter an account number with 6 to 20 digits.')
        if ifsc_code and not re.fullmatch(r'[A-Z]{4}0[A-Z0-9]{6}', ifsc_code):
            self.add_error('ifsc_code', 'Enter a valid 11-character IFSC code.')
        if cif_number and not re.fullmatch(r'[A-Za-z0-9-]{4,30}', cif_number):
            self.add_error('cif_number', 'Enter a valid CIF number using 4 to 30 letters, numbers, or hyphens.')
        return cleaned


class LeaveRecordForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
        self.fields['leave_type'].widget.attrs['class'] = 'form-select'
        employee = self.instance.employee
        if employee.date_joined:
            join_date = employee.date_joined.isoformat()
            self.fields['start_date'].widget.attrs['min'] = join_date
            self.fields['end_date'].widget.attrs['min'] = join_date
        if employee.date_left:
            last_working_day = employee.date_left.isoformat()
            self.fields['start_date'].widget.attrs['max'] = last_working_day
            self.fields['end_date'].widget.attrs['max'] = last_working_day

    class Meta:
        model = LeaveRecord
        fields = ['leave_type', 'start_date', 'end_date', 'reason']
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'end_date': forms.DateInput(attrs={'type': 'date'}),
            'reason': forms.TextInput(attrs={'placeholder': 'Optional note'}),
        }

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get('start_date')
        end = cleaned.get('end_date')
        if start and end and end < start:
            self.add_error('end_date', 'End date cannot be before the start date.')
        employee = self.instance.employee
        if start and employee.date_joined and start < employee.date_joined:
            self.add_error('start_date', 'Leave cannot start before the employee’s joining date.')
        if end and employee.date_left and end > employee.date_left:
            self.add_error('end_date', 'Leave cannot end after the employee’s last working day.')
        if start and end:
            conflicting = LeaveRecord.objects.filter(
                employee=self.instance.employee,
                status__in=['PENDING', 'APPROVED'],
                start_date__lte=end,
                end_date__gte=start,
            )
            if conflicting.exists():
                raise ValidationError('This employee already has a pending or approved leave in those dates.')
            if AttendanceRegularizationRequest.objects.filter(
                employee=self.instance.employee,
                status__in=['PENDING', 'APPROVED'],
                work_date__gte=start,
                work_date__lte=end,
            ).exists():
                raise ValidationError('A pending or approved attendance regularization already covers these dates.')
        return cleaned


class AttendanceRegularizationForm(forms.ModelForm):
    class Meta:
        model = AttendanceRegularizationRequest
        fields = ['work_date', 'punched_in_time', 'punched_out_time', 'reason']
        widgets = {
            'work_date': forms.DateInput(attrs={'type': 'date'}),
            'punched_in_time': forms.TimeInput(attrs={'type': 'time'}),
            'punched_out_time': forms.TimeInput(attrs={'type': 'time'}),
            'reason': forms.TextInput(attrs={'placeholder': 'Why do you need to regularize attendance?'}),
        }

    def __init__(self, *args, employee, **kwargs):
        self.employee = employee
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
        self.fields['work_date'].widget.attrs['max'] = timezone.localdate().isoformat()
        if employee.date_joined:
            self.fields['work_date'].widget.attrs['min'] = employee.date_joined.isoformat()
        if employee.date_left:
            self.fields['work_date'].widget.attrs['max'] = employee.date_left.isoformat()

    def clean(self):
        cleaned = super().clean()
        work_date = cleaned.get('work_date')
        punch_in = cleaned.get('punched_in_time')
        punch_out = cleaned.get('punched_out_time')
        if work_date:
            if work_date > timezone.localdate():
                self.add_error('work_date', 'Regularization can only be requested for today or an earlier date.')
            if self.employee.date_joined and work_date < self.employee.date_joined:
                self.add_error('work_date', 'Date cannot be before the employee’s joining date.')
            if self.employee.date_left and work_date > self.employee.date_left:
                self.add_error('work_date', 'Date cannot be after the employee’s last working day.')
            if AttendanceRecord.objects.filter(employee=self.employee, work_date=work_date).exists():
                self.add_error('work_date', 'Attendance is already recorded for this date.')
            if AttendanceRegularizationRequest.objects.filter(
                employee=self.employee, work_date=work_date, status__in=['PENDING', 'APPROVED']
            ).exists():
                self.add_error('work_date', 'A regularization request already exists for this date.')
            if LeaveRecord.objects.filter(
                employee=self.employee,
                status__in=['PENDING', 'APPROVED'],
                start_date__lte=work_date,
                end_date__gte=work_date,
            ).exists():
                self.add_error('work_date', 'A pending or approved leave already covers this date.')
        if punch_in and punch_out and punch_out <= punch_in:
            self.add_error('punched_out_time', 'Punch-out time must be later than punch-in time.')
        return cleaned

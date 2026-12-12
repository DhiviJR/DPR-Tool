from django import forms
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password
from django.db.models import Q
from django.utils import timezone

from accounts.models import CustomUser, UserProfile
from .models import Employee, LeaveRecord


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
        if 'user' in self.fields:
            self.fields['user'].widget.attrs['class'] = 'form-select'

    class Meta:
        model = Employee
        fields = [
            'first_name', 'last_name', 'email', 'phone',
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
            'first_name', 'last_name', 'email', 'phone', 'department',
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


class LeaveRecordForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
        self.fields['leave_type'].widget.attrs['class'] = 'form-select'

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
        return cleaned

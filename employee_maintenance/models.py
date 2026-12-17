from datetime import date, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from .storage import PrivateEmployeeProofStorage


class Employee(models.Model):
    EMPLOYMENT_TYPES = [
        ('FULL_TIME', 'Full time'),
        ('PART_TIME', 'Part time'),
        ('CONTRACT', 'Contract'),
        ('INTERN', 'Intern'),
    ]

    employee_code = models.CharField(max_length=30, unique=True, blank=True, null=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    BLOOD_GROUPS = [
        ('A+', 'A+'), ('A-', 'A-'), ('B+', 'B+'), ('B-', 'B-'),
        ('AB+', 'AB+'), ('AB-', 'AB-'), ('O+', 'O+'), ('O-', 'O-'),
    ]

    phone = models.CharField(
        max_length=30,
        blank=True,
        validators=[RegexValidator(r'^[0-9]{10}$', 'Enter exactly 10 digits.')],
    )
    blood_group = models.CharField(max_length=3, choices=BLOOD_GROUPS, blank=True)
    government_proof_image = models.ImageField(
        upload_to='employee_government_proofs/',
        storage=PrivateEmployeeProofStorage(), blank=True, null=True,
    )
    department = models.CharField(max_length=100, blank=True)
    designation = models.CharField(max_length=100, blank=True)
    employment_type = models.CharField(max_length=20, choices=EMPLOYMENT_TYPES, default='FULL_TIME')
    date_joined = models.DateField()
    date_left = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='employee_record',
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['first_name', 'last_name', 'employee_code']

    def __str__(self):
        return f'{self.employee_code} - {self.full_name}'

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.employee_code:
            self.employee_code = f'EMP-{self.pk}'
            super().save(update_fields=['employee_code', 'updated_at'])

    @property
    def full_name(self):
        return ' '.join(part for part in (self.first_name, self.last_name) if part).strip()

    @property
    def years_of_service(self):
        end = self.date_left or timezone.localdate()
        years = end.year - self.date_joined.year
        if (end.month, end.day) < (self.date_joined.month, self.date_joined.day):
            years -= 1
        return max(years, 0)

    @property
    def service_length(self):
        end = self.date_left or timezone.localdate()
        years = end.year - self.date_joined.year
        months = end.month - self.date_joined.month
        if end.day < self.date_joined.day:
            months -= 1
        if months < 0:
            years -= 1
            months += 12
        return f'{max(years, 0)}y {months}m'

    def clean(self):
        super().clean()
        if self.date_left and self.date_left < self.date_joined:
            raise ValidationError({'date_left': 'Last working day cannot be before the joining date.'})
        if self.date_joined and self.date_joined > timezone.localdate():
            raise ValidationError({'date_joined': 'Joining date cannot be in the future.'})
        if self.is_active and self.date_left:
            raise ValidationError({'date_left': 'Clear the last working day for an active employee.'})
        if self.user_id and self.user.role != 'EMPLOYEE':
            raise ValidationError({'user': 'Only an account with the EMPLOYEE role can be linked here.'})


class EmployeeExperience(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='experiences')
    company_name = models.CharField(max_length=200)
    designation = models.CharField(max_length=150, blank=True)
    years_worked = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    responsibilities = models.TextField(blank=True)

    class Meta:
        ordering = ['-end_date', '-start_date', 'company_name']

    def __str__(self):
        return f'{self.company_name} - {self.employee.full_name}'

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({'end_date': 'End date cannot be before start date.'})
        if self.years_worked is not None and self.years_worked < 0:
            raise ValidationError({'years_worked': 'Years worked cannot be negative.'})


class EmployeeEducation(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='education_records')
    course = models.CharField(max_length=200)
    institution = models.CharField(max_length=200, blank=True)
    start_year = models.PositiveSmallIntegerField(null=True, blank=True)
    end_year = models.PositiveSmallIntegerField(null=True, blank=True)
    year_of_passing = models.PositiveSmallIntegerField(null=True, blank=True)
    marks = models.CharField(max_length=30, blank=True)

    class Meta:
        ordering = ['-year_of_passing', '-end_year', 'course']

    def __str__(self):
        return f'{self.course} - {self.employee.full_name}'

    def clean(self):
        super().clean()
        if self.start_year and self.end_year and self.end_year < self.start_year:
            raise ValidationError({'end_year': 'End year cannot be before start year.'})


class EmployeeBankDetails(models.Model):
    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, related_name='bank_details')
    account_holder_name = models.CharField(max_length=200, blank=True)
    account_number = models.CharField(max_length=50, blank=True)
    bank_name = models.CharField(max_length=150, blank=True)
    ifsc_code = models.CharField(max_length=20, blank=True)
    cif_number = models.CharField(max_length=50, blank=True)
    branch_name = models.CharField(max_length=150, blank=True)

    def __str__(self):
        return f'Bank details - {self.employee.full_name}'


class Holiday(models.Model):
    day = models.DateField(unique=True)
    name = models.CharField(max_length=160)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['day']

    def __str__(self):
        return f'{self.day} - {self.name}'


class LeaveRecord(models.Model):
    LEAVE_TYPES = [
        ('ANNUAL', 'Privilege leave (PL)'),
        ('SICK', 'Sick leave (SL)'),
        ('CASUAL', 'Casual leave (CL)'),
        ('UNPAID', 'Unpaid leave'),
        ('OTHER', 'Other'),
    ]
    STATUSES = [
        ('PENDING', 'Pending'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
    ]

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='leave_records')
    leave_type = models.CharField(max_length=20, choices=LEAVE_TYPES, default='ANNUAL')
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=20, choices=STATUSES, default='PENDING')
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='reviewed_employee_leaves',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-start_date', '-created_at']

    def __str__(self):
        return f'{self.employee} - {self.get_leave_type_display()} ({self.start_date})'

    @property
    def leave_days(self):
        """Weekdays inclusive, excluding uploaded company holidays."""
        if not self.start_date or not self.end_date or self.end_date < self.start_date:
            return 0
        holidays = set(Holiday.objects.filter(day__range=(self.start_date, self.end_date)).values_list('day', flat=True))
        return sum(
            1 for day_number in range((self.end_date - self.start_date).days + 1)
            if (self.start_date.weekday() + day_number) % 7 < 5
            and self.start_date + timedelta(days=day_number) not in holidays
        )

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({'end_date': 'End date cannot be before the start date.'})
        if self.employee_id and self.start_date and self.end_date:
            conflicting = LeaveRecord.objects.filter(
                employee_id=self.employee_id,
                status__in=['PENDING', 'APPROVED'],
                start_date__lte=self.end_date,
                end_date__gte=self.start_date,
            )
            if self.pk:
                conflicting = conflicting.exclude(pk=self.pk)
            if conflicting.exists() and self.status in ['PENDING', 'APPROVED']:
                raise ValidationError('This employee already has a pending or approved leave in those dates.')


class AttendanceRecord(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='attendance_records')
    work_date = models.DateField()
    punched_in_at = models.DateTimeField()
    punched_out_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-work_date', '-punched_in_at']
        constraints = [
            models.UniqueConstraint(fields=['employee', 'work_date'], name='unique_employee_attendance_per_day'),
        ]

    def __str__(self):
        return f'{self.employee} - {self.work_date}'

    @property
    def duration_text(self):
        if not self.punched_out_at:
            return 'In progress'
        seconds = max(0, int((self.punched_out_at - self.punched_in_at).total_seconds()))
        hours, remaining = divmod(seconds // 60, 60)
        return f'{hours}h {remaining}m'

    def clean(self):
        super().clean()
        if self.punched_out_at and self.punched_in_at and self.punched_out_at < self.punched_in_at:
            raise ValidationError({'punched_out_at': 'Punch-out time cannot be earlier than punch-in.'})


class AttendanceRegularizationRequest(models.Model):
    STATUSES = [
        ('PENDING', 'Pending'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
    ]

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='regularization_requests')
    work_date = models.DateField()
    punched_in_time = models.TimeField()
    punched_out_time = models.TimeField()
    reason = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=20, choices=STATUSES, default='PENDING')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='attendance_regularization_requests')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='reviewed_attendance_regularizations')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-work_date', '-created_at']

    def __str__(self):
        return f'{self.employee} - regularization for {self.work_date}'

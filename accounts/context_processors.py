def rbac_context(request):
    """
    Context processor to inject RBAC role flags and module visibility booleans into template context.
    """
    if not hasattr(request, 'user') or not request.user.is_authenticated:
        return {
            'user_role': None,
            'is_admin': False,
            'is_sales': False,
            'is_purchase': False,
            'is_accounts': False,
            'is_employee': False,
            'is_app_engineer': False,
            'is_business_developer': False,
            'employee_portal': None,
            'employee_open_attendance': None,
            'employee_today_attendance': None,
            'employee_last_attendance': None,
            'can_view_rfq': False,
            'can_view_customer_order': False,
            'can_view_dpr': False,
            'can_view_customer_po': False,
            'can_view_supplier_po': False,
            'can_view_accounts': False,
            'can_view_masters': False,
            'can_view_customer_details': False,
            'can_view_employee_maintenance': False,
        }

    role = getattr(request.user, 'role', 'ADMIN')
    is_business_developer = (role == 'BUSINESS_DEVELOPER')
    is_admin = (role == 'ADMIN' or is_business_developer or request.user.is_superuser)
    is_sales = (role == 'SALES')
    is_purchase = (role == 'PURCHASE')
    is_accounts = (role == 'ACCOUNTS')
    is_employee = (role == 'EMPLOYEE')
    is_app_engineer = (role == 'APP_ENGINEER')

    employee_portal = None
    employee_open_attendance = None
    employee_today_attendance = None
    employee_last_attendance = None
    if is_employee:
        from django.utils import timezone
        from employee_maintenance.models import Employee
        try:
            employee_portal = request.user.employee_record
            if employee_portal.is_active:
                today = timezone.localdate()
                employee_last_attendance = employee_portal.attendance_records.order_by(
                    '-work_date', '-punched_in_at'
                ).first()
                employee_open_attendance = employee_portal.attendance_records.filter(
                    punched_out_at__isnull=True
                ).order_by('-punched_in_at').first()
                employee_today_attendance = employee_portal.attendance_records.filter(
                    work_date=today
                ).first()
        except Employee.DoesNotExist:
            pass

    return {
        'user_role': role,
        'is_admin': is_admin,
        'is_business_developer': is_business_developer,
        'is_sales': is_sales,
        'is_purchase': is_purchase,
        'is_accounts': is_accounts,
        'is_employee': is_employee,
        'is_app_engineer': is_app_engineer,
        'employee_portal': employee_portal,
        'employee_open_attendance': employee_open_attendance,
        'employee_today_attendance': employee_today_attendance,
        'employee_last_attendance': employee_last_attendance,
        'can_view_rfq': is_admin or is_sales or is_app_engineer,
        'can_view_customer_order': is_admin or is_purchase,
        'can_view_dpr': is_admin or is_purchase or is_app_engineer,
        'can_view_customer_po': is_admin or is_sales,
        'can_view_supplier_po': is_admin or is_purchase,
        'can_view_accounts': is_admin or is_accounts,
        'can_view_masters': is_admin,
        'can_view_customer_details': is_admin or is_sales,
        'can_view_employee_maintenance': is_admin,
    }

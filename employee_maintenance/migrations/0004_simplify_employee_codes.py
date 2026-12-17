import re

from django.db import migrations


def simplify_employee_codes(apps, schema_editor):
    Employee = apps.get_model('employee_maintenance', 'Employee')
    database = schema_editor.connection.alias
    for employee in Employee.objects.using(database).all().only('pk', 'employee_code').iterator():
        match = re.fullmatch(r'EMP-0+(\d+)', employee.employee_code or '')
        if not match:
            continue
        simple_code = f'EMP-{int(match.group(1))}'
        if not Employee.objects.using(database).filter(employee_code=simple_code).exclude(pk=employee.pk).exists():
            Employee.objects.using(database).filter(pk=employee.pk).update(employee_code=simple_code)


class Migration(migrations.Migration):
    dependencies = [
        ('employee_maintenance', '0003_alter_employee_employee_code'),
    ]

    operations = [
        migrations.RunPython(simplify_employee_codes, migrations.RunPython.noop),
    ]

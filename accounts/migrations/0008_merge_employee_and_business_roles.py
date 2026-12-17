from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0004_alter_userprofile_role'),
        ('accounts', '0007_alter_userprofile_role'),
    ]

    operations = [
        migrations.AlterField(
            model_name='userprofile',
            name='role',
            field=models.CharField(
                choices=[
                    ('ADMIN', 'ADMIN'),
                    ('SALES', 'SALES'),
                    ('PURCHASE', 'PURCHASE'),
                    ('ACCOUNTS', 'ACCOUNTS'),
                    ('EMPLOYEE', 'EMPLOYEE'),
                    ('APP_ENGINEER', 'Application Engineer'),
                    ('BUSINESS_DEVELOPER', 'Business Developer'),
                ],
                default='ADMIN',
                max_length=20,
            ),
        ),
    ]

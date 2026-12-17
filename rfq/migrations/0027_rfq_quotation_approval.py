from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('rfq', '0026_update_fy_26_27_quotations'),
    ]

    operations = [
        migrations.AddField(
            model_name='rfq',
            name='quotation_approval_status',
            field=models.CharField(
                choices=[
                    ('NONE', 'Not Sent For Approval'),
                    ('PENDING', 'Pending Admin Approval'),
                    ('APPROVED', 'Approved By Admin'),
                    ('DENIED', 'Denied By Admin'),
                ],
                db_index=True,
                default='NONE',
                help_text='Admin approval state of the prepared quotation',
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name='rfq',
            name='quotation_approval_requested_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='rfq',
            name='quotation_approval_requested_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='rfq_quotation_approval_requests',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name='rfq',
            name='quotation_approval_decided_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='rfq',
            name='quotation_approval_decided_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='rfq_quotation_approval_decisions',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name='rfq',
            name='quotation_approval_remarks',
            field=models.TextField(blank=True, null=True),
        ),
    ]

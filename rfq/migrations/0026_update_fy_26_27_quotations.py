from datetime import datetime, timezone as dt_timezone
import re
from django.db import migrations


def update_april_2026_quotations_to_fy_26_27(apps, schema_editor):
    RFQQuotation = apps.get_model('rfq', 'RFQQuotation')
    DPR = apps.get_model('dpr', 'DPR')

    fy_start_dt = datetime(2026, 4, 1, 0, 0, 0, tzinfo=dt_timezone.utc)
    pattern = re.compile(r'([/_])25-26((?:_R\d+)?)$', re.IGNORECASE)

    for q in RFQQuotation.objects.filter(created_at__gte=fy_start_dt).iterator():
        q_no = q.quotation_number or ''
        if pattern.search(q_no):
            new_q_no = pattern.sub(r'\g<1>26-27\g<2>', q_no)
            if new_q_no != q_no and not RFQQuotation.objects.filter(rfq_id=q.rfq_id, quotation_number=new_q_no).exists():
                q.quotation_number = new_q_no
                q.save(update_fields=['quotation_number'])

    for dpr in DPR.objects.filter(created_at__gte=fy_start_dt).iterator():
        q_no = dpr.quotation_number or ''
        if pattern.search(q_no):
            new_q_no = pattern.sub(r'\g<1>26-27\g<2>', q_no)
            if new_q_no != q_no:
                dpr.quotation_number = new_q_no
                dpr.save(update_fields=['quotation_number'])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('rfq', '0025_sync_sent_quotations'),
        ('dpr', '0010_dpr_source_email'),
    ]

    operations = [
        migrations.RunPython(update_april_2026_quotations_to_fy_26_27, noop_reverse),
    ]

import re
from django.db import migrations


EXTRA_POINT_14 = (
    'Any changes to product specifications or descriptions require a revised '
    'quotation from MES; orders will be processed strictly as per the approved quotation.'
)


def update_existing_quotation_terms(apps, schema_editor):
    RFQQuotation = apps.get_model('rfq', 'RFQQuotation')
    for q in RFQQuotation.objects.all().iterator():
        snapshot = q.products_snapshot
        if not isinstance(snapshot, list):
            continue
        changed = False
        for item in snapshot:
            if not isinstance(item, dict):
                continue
            terms = item.get('custom_terms')
            if not isinstance(terms, list) or not terms:
                continue
            new_terms = [
                re.sub(r'mesinstruments@gmail\.com', 'info@mesinstruments.co.in', str(t), flags=re.IGNORECASE)
                for t in terms
            ]
            if not any('Any changes to product specifications or descriptions require a revised quotation from MES' in t for t in new_terms):
                new_terms.append(EXTRA_POINT_14)
            if new_terms != terms:
                item['custom_terms'] = new_terms
                changed = True
        if changed:
            q.products_snapshot = snapshot
            q.save(update_fields=['products_snapshot'])


class Migration(migrations.Migration):

    dependencies = [
        ('rfq', '0029_rfq_quotation_sub_category'),
    ]

    operations = [
        migrations.RunPython(update_existing_quotation_terms, migrations.RunPython.noop),
    ]

from django.db import migrations


DEFAULT_REGIONS = [
    ('Chennai', '33'),
    ('Coimbatore', '33'),
    ('Hosur', '33'),
]


def seed_regions(apps, schema_editor):
    Region = apps.get_model('customers', 'Region')
    for name, state_code in DEFAULT_REGIONS:
        Region.objects.get_or_create(name=name, defaults={'state_code': state_code})


def unseed_regions(apps, schema_editor):
    Region = apps.get_model('customers', 'Region')
    Region.objects.filter(name__in=[name for name, _ in DEFAULT_REGIONS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('customers', '0013_region'),
    ]

    operations = [
        migrations.RunPython(seed_regions, unseed_regions),
    ]

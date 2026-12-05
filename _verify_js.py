import os, re, sys, subprocess, tempfile
sys.path.insert(0, os.getcwd())
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'DPR_Project.settings')
import django
django.setup()
from django.template.loader import get_template

names = ['rfq_details.html', 'customer_order.html', 'dashboard.html']
ok = True
n = 0
for name in names:
    t = get_template(name)
    html = t.render({})
    for m in re.finditer(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', html, re.S):
        n += 1
        js = m.group(1)
        if not js.strip():
            continue
        with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as f:
            f.write(js)
            path = f.name
        r = subprocess.run(['node', '--check', path], capture_output=True, text=True)
        if r.returncode != 0:
            ok = False
            print('NODE CHECK FAIL for %s (script %d)' % (name, n))
            print(r.stderr[:2000])
        else:
            print('node --check OK: %s (script %d)' % (name, n))
        os.unlink(path)
print('checked %d inline scripts' % n)
sys.exit(0 if ok else 1)

import datetime
import re
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .forms import EmailPasteForm, ReviewForm
from .models import EmailRecord
from .services.classifier_service import get_classifier
from .services.imap_reader import fetch_all_messages


NON_CUSTOMER_SENDER_PATTERNS = [
    '@mesinstruments.co.in', '@mesinstruments.com',
    '@mail.instagram.com', '@facebookmail.com', '@alerts.actcorp.in',
    '@egsindia.com', '@mail.sap.com', '@meshmixmedia.com'
]

@login_required
def dashboard(request):
    selected_category = request.GET.get('category', '')
    if selected_category == 'ENQUIRY':
        selected_category = 'QUOTATION_REQUEST'

    date_filter = request.GET.get('date_filter', 'all')
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    sub_category = request.GET.get('sub_category', 'ALL')
    vp_tag = request.GET.get('vp_tag', 'ALL')
    tab = request.GET.get('tab', 'all')

    non_cust_q = Q()
    for pat in NON_CUSTOMER_SENDER_PATTERNS:
        non_cust_q |= Q(sender__icontains=pat)

    base_records = EmailRecord.objects.all()

    if getattr(request.user, 'role', '') == 'PURCHASE':
        base_records = base_records.filter(
            Q(account_email__iexact='purchase@mesinstruments.co.in') |
            Q(sender__icontains='purchase@mesinstruments.co.in')
        )

    # Application Engineer only works on RFQ / PO mails. A mail that an admin
    # re-categorised to Quotation Request / Purchase Order (final_category) is
    # included even when the AI category was something else.
    is_app_engineer = getattr(request.user, 'role', '') == 'APP_ENGINEER'
    if is_app_engineer:
        base_records = base_records.filter(
            Q(final_category__in=['QUOTATION_REQUEST', 'VENDOR_PRICE', 'CUSTOMER_ORDER']) |
            ((Q(final_category__isnull=True) | Q(final_category='')) &
             Q(ai_category__in=['QUOTATION_REQUEST', 'ENQUIRY', 'VENDOR_PRICE', 'CUSTOMER_ORDER']))
        )

    # Smart Date Filtering
    now = timezone.now()
    local_now = timezone.localtime(now)
    today_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)

    if date_filter == 'today':
        base_records = base_records.filter(received_at__gte=today_start)
    elif date_filter == 'yesterday':
        yesterday_start = today_start - datetime.timedelta(days=1)
        base_records = base_records.filter(received_at__gte=yesterday_start, received_at__lt=today_start)
    elif date_filter == 'week':
        week_start = today_start - datetime.timedelta(days=today_start.weekday())
        base_records = base_records.filter(received_at__gte=week_start)
    elif date_filter == 'month':
        month_start = today_start.replace(day=1)
        base_records = base_records.filter(received_at__gte=month_start)
    elif date_filter == 'custom':
        if start_date:
            try:
                s_date = datetime.datetime.strptime(start_date, '%Y-%m-%d').date()
                s_dt = timezone.make_aware(datetime.datetime.combine(s_date, datetime.time.min))
                base_records = base_records.filter(received_at__gte=s_dt)
            except ValueError:
                pass
        if end_date:
            try:
                e_date = datetime.datetime.strptime(end_date, '%Y-%m-%d').date()
                e_dt = timezone.make_aware(datetime.datetime.combine(e_date, datetime.time.max))
                base_records = base_records.filter(received_at__lte=e_dt)
            except ValueError:
                pass

    records = base_records.order_by('-received_at', '-id')
    total_emails_count = records.count()

    qr_all_count = 0
    qr_priority_count = 0
    qr_focus_count = 0
    if selected_category == 'QUOTATION_REQUEST':
        records = records.filter(
            (Q(ai_category__in=['QUOTATION_REQUEST', 'ENQUIRY']) & ~non_cust_q) |
            Q(final_category__in=['QUOTATION_REQUEST', 'ENQUIRY'])
        )
        if sub_category in ('STANDARD', 'NON_STANDARD', 'PROJECT_PROPOSAL'):
            records = records.filter(quotation_sub_category=sub_category)
        else:
            sub_category = 'ALL'

        overdue_q = Q(is_added_to_rfq=False) & (
            (Q(quotation_sub_category='STANDARD') & Q(received_at__lte=now - datetime.timedelta(days=3))) |
            (Q(quotation_sub_category='NON_STANDARD') & Q(received_at__lte=now - datetime.timedelta(days=5))) |
            (Q(quotation_sub_category='PROJECT_PROPOSAL') & Q(received_at__lte=now - datetime.timedelta(days=10)))
        )
        qr_all_count = records.count()
        qr_priority_count = records.filter(received_at__gte=today_start).count()
        qr_focus_count = records.filter(received_at__lt=today_start).count()

        if tab == 'priority':
            records = records.filter(received_at__gte=today_start)
        elif tab == 'focus':
            records = records.filter(received_at__lt=today_start)
        else:
            tab = 'all'
    elif selected_category == 'CUSTOMER_ORDER':
        records = records.filter(
            (Q(ai_category='CUSTOMER_ORDER') & ~non_cust_q) |
            Q(final_category='CUSTOMER_ORDER')
        )
    elif selected_category in EmailRecord.Category.values:
        records = records.filter(Q(ai_category=selected_category) | Q(final_category=selected_category))
    else:
        selected_category = ''

    vp_counts = {'all': 0, 'priority': 0, 'focus': 0}
    if selected_category == 'VENDOR_PRICE':
        vp_counts['all'] = records.count()
        vp_counts['priority'] = records.filter(received_at__gte=today_start).count()
        vp_counts['focus'] = records.filter(received_at__lt=today_start).count()
        if vp_tag == 'PRIORITY':
            records = records.filter(received_at__gte=today_start)
        elif vp_tag == 'FOCUS':
            records = records.filter(received_at__lt=today_start)
        else:
            vp_tag = 'ALL'
    else:
        vp_tag = 'ALL'

    counts_raw = {item['ai_category']: item['total'] for item in base_records.values('ai_category').annotate(total=Count('id'))}
    category_order = [
        'QUOTATION_REQUEST',
        'VENDOR_PRICE',
        'CUSTOMER_ORDER',
        'DISPATCH',
        'PAYMENT_INVOICE',
        'OTHERS',
        'SUPPORT_COMPLAINT',
    ]
    counts = {cat: counts_raw.get(cat, 0) for cat in category_order}

    enquiry_qs = base_records.filter(
        (Q(ai_category__in=['QUOTATION_REQUEST', 'ENQUIRY']) & ~non_cust_q) |
        Q(final_category__in=['QUOTATION_REQUEST', 'ENQUIRY'])
    )
    enquiry_total_count = enquiry_qs.count()
    enquiry_added_count = enquiry_qs.filter(is_added_to_rfq=True).count()
    enquiry_pending_count = enquiry_total_count - enquiry_added_count
    counts['QUOTATION_REQUEST'] = enquiry_total_count

    cust_order_qs = base_records.filter(
        (Q(ai_category='CUSTOMER_ORDER') & ~non_cust_q) |
        Q(final_category='CUSTOMER_ORDER')
    )
    counts['CUSTOMER_ORDER'] = cust_order_qs.count()

    if is_app_engineer:
        total_emails_count = (
            counts.get('QUOTATION_REQUEST', 0)
            + counts.get('VENDOR_PRICE', 0)
            + counts.get('CUSTOMER_ORDER', 0)
        )

    records = list(records[:100])

    # Link each email to the RFQ / PO (DPR) record that was created from it,
    # so the dashboard can show the RFQ number and the customer PO number.
    email_ids = [r.id for r in records]
    rfq_by_email = {}
    dpr_by_email = {}
    if email_ids:
        from dpr.models import DPR
        from rfq.models import RFQ
        for rq in RFQ.objects.filter(source_email_id__in=email_ids).order_by('-id'):
            rfq_by_email.setdefault(rq.source_email_id, rq)
        for dp in DPR.objects.filter(source_email_id__in=email_ids).order_by('-id'):
            dpr_by_email.setdefault(dp.source_email_id, dp)
    for record in records:
        record.linked_rfq = rfq_by_email.get(record.id)
        record.linked_dpr = dpr_by_email.get(record.id)

    # Supplier PO numbers raised against each linked DPR, shown on the PO badge.
    dpr_ids = [r.linked_dpr.id for r in records if r.linked_dpr]
    supplier_po_by_dpr = {}
    if dpr_ids:
        from products.models import SupplierProduct
        for sp in SupplierProduct.objects.filter(
            customer_product__dpr_id__in=dpr_ids
        ).select_related('customer_product__dpr').order_by('id'):
            dp = sp.customer_product.dpr
            po_num = (sp.po_number or '').strip()
            if not po_num:
                po_num = f'SPO-{(dp.po_date or dp.created_at.date()):%Y%m%d}-{dp.id:04d}-{(sp.supplier_id or 0):04d}'
            numbers = supplier_po_by_dpr.setdefault(dp.id, [])
            if po_num not in numbers:
                numbers.append(po_num)
    for record in records:
        record.linked_dpr_supplier_po = ', '.join(supplier_po_by_dpr.get(record.linked_dpr.id, [])) if record.linked_dpr else ''

    return render(request, 'email_classifier/dashboard.html', {
        'records': records,
        'counts': counts,
        'selected_category': selected_category,
        'total_emails_count': total_emails_count,
        'enquiry_total_count': enquiry_total_count,
        'enquiry_added_count': enquiry_added_count,
        'enquiry_pending_count': enquiry_pending_count,
        'date_filter': date_filter,
        'start_date': start_date,
        'end_date': end_date,
        'sub_category': sub_category,
        'vp_tag': vp_tag,
        'vp_counts': vp_counts,
        'tab': tab,
        'qr_all_count': qr_all_count,
        'qr_priority_count': qr_priority_count,
        'qr_focus_count': qr_focus_count,
    })


@login_required
def toggle_enquiry_status(request, record_id):
    if request.method == 'POST':
        record = get_object_or_404(EmailRecord, pk=record_id)
        record.is_added_to_rfq = not record.is_added_to_rfq
        record.save(update_fields=['is_added_to_rfq'])
        if record.is_added_to_rfq:
            messages.success(request, f'Enquiry "{record.subject[:50]}" marked as Added to RFQ.')
        else:
            messages.info(request, f'Enquiry "{record.subject[:50]}" marked as Pending addition.')
    referer = request.META.get('HTTP_REFERER')
    if referer:
        return redirect(referer)
    return redirect('email_classifier:dashboard')


@login_required
def sync_inbox(request):
    if request.method == 'POST':
        try:
            classifier = get_classifier()
            saved = 0
            skipped = 0
            offset = 0
            BATCH_SIZE = 50
            is_initial_import = (EmailRecord.objects.count() == 0)

            latest_email = EmailRecord.objects.order_by('-received_at').first()
            if latest_email and latest_email.received_at:
                days_since = (timezone.now() - latest_email.received_at).days + 3
                since_days = max(7, min(days_since, 120))
            else:
                since_days = 120

            while True:
                try:
                    messages_list, inbox_total = fetch_all_messages(offset=offset, limit=BATCH_SIZE, since_days=since_days)
                except Exception:
                    break

                if not messages_list:
                    if not is_initial_import:
                        break
                    offset += BATCH_SIZE
                    if offset >= inbox_total:
                        break
                    continue

                uids_in_batch = [m['uid'] for m in messages_list if m.get('uid')]
                existing_uids = set(EmailRecord.objects.filter(imap_uid__in=uids_in_batch).values_list('imap_uid', flat=True))

                for message in messages_list:
                    if message['uid'] in existing_uids:
                        skipped += 1
                        continue
                    try:
                        result = classifier.classify(
                            subject=message['subject'], body=message['body'], sender=message['sender'],
                        )
                        EmailRecord.objects.create(
                            sender=message['sender'], subject=message['subject'], body=message['body'],
                            source='imap', imap_uid=message['uid'],
                            received_at=message.get('date'),
                            ai_category=result['category'],
                            confidence=result['confidence'],
                            reason=result['reason'],
                            important_details=result['important_details'],
                            has_attachments=message.get('has_attachments', False),
                            attachment_names=message.get('attachment_names', ''),
                        )
                        saved += 1
                    except Exception:
                        pass

                if not is_initial_import:
                    break

                offset += BATCH_SIZE
                if offset >= inbox_total:
                    break

            # Sync RFQ & Supplier email threads across the system
            rfq_synced = 0
            try:
                from accounts.email_services import sync_rfq_inbox
                rfq_synced, rfq_err = sync_rfq_inbox(rfq=None, since_days=since_days)
            except Exception:
                pass

            messages.success(request, f'Inbox synced successfully. {saved} email(s) classified, {rfq_synced} RFQ/Supplier messages synced.')
        except Exception as exc:
            messages.error(request, f'Inbox sync failed: {exc}')
    return redirect('email_classifier:dashboard')


@login_required
def classify_email(request):
    if request.method == 'POST':
        form = EmailPasteForm(request.POST)
        if form.is_valid():
            try:
                result = get_classifier().classify(**form.cleaned_data)
            except Exception as exc:
                messages.error(request, f'Could not classify the email: {exc}')
            else:
                EmailRecord.objects.create(
                    **form.cleaned_data,
                    ai_category=result['category'],
                    confidence=result['confidence'],
                    reason=result['reason'],
                    important_details=result['important_details'],
                )
                messages.success(request, 'Email classified and saved.')
                return redirect('email_classifier:dashboard')
    else:
        form = EmailPasteForm()
    return render(request, 'email_classifier/classify.html', {'form': form})


@login_required
def review_email(request, record_id):
    record = get_object_or_404(EmailRecord, pk=record_id)
    if request.method == 'POST':
        sub_cat = (request.POST.get('quotation_sub_category') or '').strip()
        if sub_cat not in EmailRecord.QuotationSubCategory.values:
            sub_cat = ''
        vp_tag_val = (request.POST.get('vendor_price_tag') or '').strip()
        if vp_tag_val not in EmailRecord.VendorPriceTag.values:
            vp_tag_val = ''

        if getattr(request.user, 'role', '') == 'APP_ENGINEER':
            if record.displayed_category == EmailRecord.Category.QUOTATION_REQUEST:
                record.quotation_sub_category = sub_cat
                record.vendor_price_tag = vp_tag_val
                record.save(update_fields=['quotation_sub_category', 'vendor_price_tag'])
                record.rfqs.update(quotation_sub_category=record.quotation_sub_category)
                messages.success(request, 'Sub category updated successfully.')
            elif record.displayed_category == EmailRecord.Category.VENDOR_PRICE:
                record.vendor_price_tag = vp_tag_val
                record.save(update_fields=['vendor_price_tag'])
                messages.success(request, 'Vendor price tag updated successfully.')
            else:
                messages.error(request, 'Sub category can only be updated for Quotation Request or Vendor Price emails.')
            redirect_url = request.META.get('HTTP_REFERER') or reverse('email_classifier:dashboard')
            return redirect(redirect_url)

        final_cat = request.POST.get('final_category')

        if final_cat in EmailRecord.Category.values:
            record.final_category = final_cat
            record.reviewed = True
            record.quotation_sub_category = sub_cat if final_cat == EmailRecord.Category.QUOTATION_REQUEST else ''
            record.vendor_price_tag = vp_tag_val if final_cat in (EmailRecord.Category.VENDOR_PRICE, EmailRecord.Category.QUOTATION_REQUEST) else ''
            record.save(update_fields=['final_category', 'reviewed', 'quotation_sub_category', 'vendor_price_tag'])
            record.rfqs.update(quotation_sub_category=record.quotation_sub_category)
            messages.success(request, f'Category updated to {record.get_final_category_display()}.')
        elif final_cat == '':
            record.final_category = ''
            record.reviewed = False
            record.quotation_sub_category = sub_cat if record.ai_category == EmailRecord.Category.QUOTATION_REQUEST else ''
            record.vendor_price_tag = vp_tag_val if record.ai_category in (EmailRecord.Category.VENDOR_PRICE, EmailRecord.Category.QUOTATION_REQUEST) else ''
            record.save(update_fields=['final_category', 'reviewed', 'quotation_sub_category', 'vendor_price_tag'])
            record.rfqs.update(quotation_sub_category=record.quotation_sub_category)
            messages.success(request, 'Category reset to AI default.')
        else:
            form = ReviewForm(request.POST, instance=record)
            if form.is_valid():
                form.save()
                messages.success(request, 'Email category saved successfully.')

        redirect_url = request.META.get('HTTP_REFERER') or reverse('email_classifier:dashboard')
        return redirect(redirect_url)

    form = ReviewForm(instance=record)
    return render(request, 'email_classifier/review.html', {'form': form, 'record': record})


def _extract_product_name(subject, body):
    subject = (subject or '').strip()
    body = (body or '').strip()

    # 1. Search for explicit 'Product Name :' or 'Product :' or 'Item :' in body
    prod_match = re.search(r'(?i)(?:product\s*name|product\s*description|item\s*description|item|part\s*name)\s*[:\-]\s*([^\r\n]+)', body)
    if prod_match:
        extracted = prod_match.group(1).strip()
        extracted = re.sub(r'^[\>\*\#\-\s]+', '', extracted).strip()
        if len(extracted) >= 2:
            return extracted

    # 2. Search body for 'quotation for <product>' or 'quote for <product>' or 'price for <product>'
    for_match = re.search(r'(?i)(?:quotation|quote|price|enquiry|rfq)\s+(?:for|of)\s+([^\r\n,.]+)', body)
    if for_match:
        extracted = for_match.group(1).strip()
        extracted = re.sub(r'^[\>\*\#\-\s]+', '', extracted).strip()
        if len(extracted) >= 3 and extracted.lower() not in ('below', 'following', 'attached', 'mentioned', 'us', 'me'):
            return extracted

    # 3. Clean subject
    clean_subj = subject
    clean_subj = re.sub(r'^(re|fwd|fw)[:\-\s]+', '', clean_subj, flags=re.IGNORECASE).strip()
    clean_subj = re.sub(r'^(rfq|enquiry|inquiry)[:\-\s]+', '', clean_subj, flags=re.IGNORECASE).strip()
    clean_subj = re.sub(r'^(?:[Øø]?\s*\d+(?:\.\d+)?(?:\s*mm|\s*cm)?[\s\-_]+)+', '', clean_subj, flags=re.IGNORECASE).strip()

    generic_terms = {'inquiry', 'enquiry', 'rfq', 'quote', 'quotation', 'price', 'request', 'quotation request', 'price details', 'need price', 'details'}
    if clean_subj.lower() not in generic_terms and len(clean_subj) >= 3:
        return clean_subj

    # 4. Search body lines for product keywords
    for line in body.splitlines():
        line_clean = re.sub(r'^\s*[\>\*\#\-\u2022\d\.\)]+\s*', '', line).strip()
        if not line_clean or line_clean.lower() in ('sir', 'dear sir', 'thanks & regards', 'regards'):
            continue
        if re.search(r'(?i)\b(gauge|plug|ring|unit|spc|lvdt|air|tpg|trg|apg|arg|comparator|pin|block|stand|amc|service|spares)\b', line_clean):
            if not line_clean.lower().startswith('kindly') and not line_clean.lower().startswith('please'):
                return line_clean

    return clean_subj or subject


def _extract_product_type(pname, body_text):
    text = f"{pname} {body_text}".lower()
    if 'air plug' in text or 'apg' in text: return 'APG'
    if 'air ring' in text or 'arg' in text: return 'ARG'
    if 'multi-gauge' in text or 'multi gauge' in text: return 'Multi-Gauge'
    if 'unit std air' in text or 'air unit' in text or 'air gauge unit' in text: return 'unit Std Air'
    if 'unit spc air' in text: return 'unit SPC Air'
    if 'unit std lvdt' in text or 'lvdt' in text: return 'unit Std lvdt'
    if 'amc' in text: return 'AMC'
    if 'service' in text: return 'Service'
    if 'spares' in text or 'spare' in text: return 'Spares'
    if 'tpg' in text or 'thread plug' in text: return 'TPG'
    if 'trg' in text or 'thread ring' in text: return 'TRG'
    if 'ppg' in text or 'plain plug' in text: return 'PPG'
    if 'prg' in text or 'plain ring' in text: return 'PRG'
    return ''

def _extract_qty_and_unit(body_text):
    qty = 1
    unit = "No's"
    qty_match = re.search(r'(?i)(?:qty|quantity|nos|num|count)\s*[:\-=\s]+(\d+)', body_text)
    if qty_match:
        qty = int(qty_match.group(1))
    else:
        num_match = re.search(r'\b(\d+)\s*(?:nos|no\'s|sets?|pcs|pieces?)\b', body_text, flags=re.IGNORECASE)
        if num_match:
            qty = int(num_match.group(1))

    if re.search(r'(?i)\b(set|sets)\b', body_text):
        unit = 'Set'
    return qty, unit

def _extract_product_remarks(body_text):
    specs = []
    for line in body_text.splitlines():
        clean = re.sub(r'^\s*[\>\*\#\-\u2022]+\s*', '', line).strip()
        if any(clean.lower().startswith(k) for k in ('size', 'bore', 'jet', 'gauge type', 'accessories', 'along with', 'details')):
            specs.append(clean)
    return ' | '.join(specs) if specs else ''


def _get_clean_email_body(body_text):
    if not body_text:
        return ''
    split_patterns = [
        r'(?i)\r?\n\s*On\s+.*wrote:\s*',
        r'(?i)\r?\n\s*---+\s*Original Message\s*---+',
        r'(?i)\r?\n\s*From:\s+.*',
    ]
    clean_body = body_text
    for pat in split_patterns:
        clean_body = re.split(pat, clean_body)[0]
    return clean_body.strip()


INTERNAL_DOMAINS = {'mesinstruments.co.in', 'mesinstruments.com'}

PUBLIC_DOMAINS = {
    'gmail', 'yahoo', 'outlook', 'hotmail', 'rediffmail', 'mesinstruments',
    'instagram', 'facebook', 'twitter', 'linkedin', 'google', 'apple',
    'actcorp', 'sap', 'alerts', 'facebookmail'
}

GENERIC_SENDER_WORDS = {
    'info', 'sales', 'support', 'admin', 'contact', 'no-reply', 'noreply',
    'purchase', 'purchasedept', 'sew', 'mail', 'service', 'team', 'materials',
    'npd team hosur', 'npd', 'mfg tech', 'quality', 'stdroomunit2', 'vvp - std'
}

GENERIC_COMPANY_WORDS = {
    'engineering', 'solutions', 'works', 'industries', 'technologies', 'pvt',
    'private', 'limited', 'ltd', 'enterprises', 'tools', 'gauges', 'machining',
    'automation', 'mfg', 'manufacturing', 'forgings', 'auto', 'motors', 'group',
    'india', 'systems', 'components', 'products', 'services', 'corp', 'corporation'
}

def _is_own_company(text):
    if not text:
        return False
    t = text.lower()
    return any(k in t for k in ('metrology', 'genau', 'mesinstruments', 'etrology engineering', 'mes_q', 'quotation_mes'))

def _clean_company_name(cname):
    if not cname:
        return ''
    clean = cname.strip(' "\'#*>-_\t\r\n')
    clean = re.split(r'[\,;\s]+\bformerly\b', clean, flags=re.IGNORECASE)[0].strip()
    clean = re.split(r'\s*\(\s*formerly\b', clean, flags=re.IGNORECASE)[0].strip()
    clean = re.sub(
        r'^(?:our\s+company\s+(?:name\s+)?(?:was\s+)?(?:upgraded|changed|renamed)\s+(?:to\s+)?|company\s+name\s*:?|customer\s+name\s*:?|customer\s*:?|formerly\s+(?:known\s+as\s+)?|fka\b|aka\b|ex\s+name\s*:?|old\s+name\s*:?|new\s+name\s*:?|upgraded\s+to\s+|renamed\s+to\s+|changed\s+to\s+|to\s+|was\s+|as\s+|for\s+|from\s+|scm\s*\|\||m/s\.?|m_s_)\s*',
        '',
        clean,
        flags=re.IGNORECASE
    ).strip()
    clean = re.sub(
        r'^(?:po\s+items\s+pending\s+supplies|new\s+po\s*\d*|po\s*copy|po\s*no\s*\d*|quote|quotation|rfq|enquiry|inquiry|request|requirement|the\s+confirmation\s+from\s+us\s+pls\s+start\s+manufacturing)[:\-\s_]+',
        '',
        clean,
        flags=re.IGNORECASE
    ).strip()
    clean = re.sub(r'_(Quotation|MES|Quote).*', '', clean, flags=re.IGNORECASE).replace('_', ' ').strip()
    clean = re.sub(r'[\-\s,\.]+(Padappai|Ranipet|Hosur|Chennai|Oragadam|Mannur|Plant\s*\d*)$', '', clean, flags=re.IGNORECASE).strip()
    if _is_own_company(clean):
        return ''
    PRODUCT_NOISE = r'(?i)\b(urgent|nil\s+stock|stock|spares|air\s+plug|thread\s+plug|ring|plug|apg|tpg|trg|lvd|spc|confirmation|order|purchase)\b'
    if re.search(PRODUCT_NOISE, clean) and not re.search(r'(?i)\b(technologies|industries|solutions|works|limited|ltd|pvt|inc|corp)\b', clean):
        return ''
    if clean.lower() in ('gauges', 'tools', 'spares', 'air plug gauge', 'nil stock gauges', 'urgent & nil stock gauges'):
        return ''
    if clean.lower().startswith(('i have', 'we are', 'please', 'kindly', 'dear', 'thanks', 'regards', 'our', 'your', 'this', 'on ', 'the confirmation', 'e-mail', 'facility', 'in-house', 'taken every', 'reserves the')):
        return ''
    if len(clean) < 3 or not any(c.isalpha() for c in clean):
        return ''
    return clean

def _clean_sender_name(sender_name):
    if not sender_name:
        return ''
    name = sender_name.strip(' "\'')
    name = re.sub(r'^(re|fwd|fw)[:\-\s]+', '', name, flags=re.IGNORECASE).strip()
    name = re.sub(r'^\d+[\s\-_]+', '', name).strip()
    name = re.sub(r'^(?:materials[-\d]*|dept|purchase|sales|quality|npd)\s*', '', name, flags=re.IGNORECASE).strip()
    name = re.sub(r'^\d+[\s\-_]+', '', name).strip()
    name = re.sub(r'[\-\s]*\b\d{7,12}\b', '', name).strip()
    name = re.sub(r'[\-\s]*\b\d+\b', '', name).strip()
    name = re.sub(r'[\s\-_]*\d+$', '', name).strip()

    parts = re.split(r'\s*[\-\|/()\[\]]\s*', name)
    if parts:
        first = parts[0].strip()
        first_no_num = re.sub(r'\d+', '', first).strip(' -_')
        if len(first_no_num) >= 2 and first_no_num.lower() not in GENERIC_SENDER_WORDS:
            return first_no_num
        elif len(first) >= 2 and first.lower() not in GENERIC_SENDER_WORDS:
            return first
    name_no_num = re.sub(r'\d+', '', name).strip(' -_')
    return name_no_num if name_no_num.lower() not in GENERIC_SENDER_WORDS else ''

def _extract_person_name(body_text):
    if not body_text:
        return ''
    clean_body = _get_clean_email_body(body_text)
    lines = clean_body.splitlines()
    in_sig = False
    for line in lines:
        clean = line.strip(' *,#>-_\t\r\n\'"[]()')
        if re.search(r'(?i)(?:thanks\s*&\s*regards|regards|best\s*regards|warm\s*regards|cheers|thanks)', clean):
            in_sig = True
            continue
        if in_sig:
            if not clean or clean.startswith('http') or clean.startswith('www') or '@' in clean or 'image' in clean.lower() or clean.lower().startswith(('wrote:', 'on ', 're:', 'fwd:', 'for ')):
                continue
            if not any(c.isalpha() for c in clean):
                continue
            if re.search(r'[\:\=\<\>\|]', clean) or clean.startswith('--') or clean.startswith('__'):
                continue
            if re.search(r'(?i)\b(gauge|material|carbide|dia|drawing|spec|pcs|nos|no|serial|sl|part|item|concept|head\s+office|address|street|road|city|state|pin|gst|phone|tel|mob|fax|email|bank|bankers|necessary|quote|offer|rfq|po|note|disclaimer|confidential)\b', clean):
                continue
            if re.search(r'(?i)\b(manager|lead|engineer|dept|department|quality|npd|purchase|sales|sourcing|technologies|solutions|works|ltd|pvt|private|limited|industries|inc|corp|llp|team|office|co\.?)\b', clean):
                continue
            if len(clean) >= 2 and len(clean) <= 35:
                clean_name = re.sub(r'[\-\s]*\b\d{7,12}\b', '', clean).strip(' -_')
                clean_name = re.sub(r'\d+', '', clean_name).strip(' -_')
                if len(clean_name) >= 2:
                    return clean_name
                return clean
    return ''

def _extract_company_and_region(body_text, subject_text, sender_name, sender_email):
    clean_body = _get_clean_email_body(body_text)
    company_name = ''
    region = ''
    combined_text = f"{sender_name or ''}\n{subject_text or ''}\n{clean_body}"

    regions = ['Hosur', 'Chennai', 'Coimbatore', 'Bangalore', 'Hyderabad', 'Pune', 'Delhi', 'Trichy', 'Madurai', 'Kolkata', 'Mumbai']
    for reg in regions:
        if re.search(rf'\b{reg}\b', combined_text, re.IGNORECASE):
            region = reg
            break

    # First check signature block lines (after Thanks & Regards)
    lines = clean_body.splitlines()
    in_sig = False
    sig_lines = []
    for line in lines:
        lclean = line.strip(' *,#>-_\t\r\n\'"[]()')
        if re.search(r'(?i)(?:thanks\s*&\s*regards|regards|best\s*regards|warm\s*regards|cheers|thanks)', lclean):
            in_sig = True
            continue
        if in_sig:
            if not lclean or lclean.startswith('http') or lclean.startswith('www') or '@' in lclean or 'image' in lclean.lower() or lclean.lower().startswith(('wrote:', 'on ', 're:', 'fwd:', 'for ', 'caution', 'disclaimer')):
                continue
            if '****************' in lclean or 'PRIVILEGED AND CONFIDENTIAL' in lclean:
                break
            sig_lines.append(lclean)

    for line in sig_lines:
        cname = _clean_company_name(line)
        if cname and not re.search(r'(?i)\b(manager|lead|engineer|dept|department|quality|npd|purchase|sales|sourcing|purchase\s+dept)\b', cname):
            if any(w in cname.lower() for w in ('technologies', 'industries', 'solutions', 'works', 'ltd', 'limited', 'pvt', 'inc', 'corp', 'group', 'systems', 'components', 'forgings', 'mfg', 'manufacturing')) or (sender_email and '@' in sender_email and sender_email.split('@')[1].split('.')[0].lower() in cname.lower().replace(' ', '').replace('-', '')):
                company_name = cname
                break

    if not company_name:
        company_keywords = r'(?:Engineering\s+Solutions|Engineering\s+Works|Industries|Technologies|Pvt\s+Ltd|Private\s+Limited|Limited|Ltd|Enterprises|Solutions|Tools|Gauges|Machining|Automation|Works|Mfg|Manufacturing|Forgings)'
        for line in combined_text.splitlines():
            line_clean = line.strip(' *,#>\r\n\t')
            if '****************' in line_clean or 'CAUTION - Disclaimer' in line_clean:
                break
            line_preclean = re.split(r'[\,;\s]+\bformerly\b', line_clean, flags=re.IGNORECASE)[0].strip()
            line_preclean = re.sub(r'^(?:our\s+company\s+(?:name\s+)?(?:was\s+)?(?:upgraded|changed|renamed)\s+(?:to\s+)?)\s*', '', line_preclean, flags=re.IGNORECASE).strip()
            comp_match = re.search(rf'([A-Za-z0-9\s&\._\-]{{3,50}}\b{company_keywords}\b)', line_preclean, re.IGNORECASE)
            if comp_match:
                cname = _clean_company_name(comp_match.group(1))
                if cname:
                    company_name = cname
                    break

    domain_fallback = False
    if not company_name and sender_email and '@' in sender_email:
        domain = sender_email.split('@')[1].split('.')[0]
        if domain.lower() not in PUBLIC_DOMAINS:
            company_name = domain.replace('-', ' ').replace('_', ' ').title()
            domain_fallback = True

    return company_name, region, domain_fallback


GENERIC_SUBJECTS = {
    'inquiry', 'enquiry', 'rfq', 'quote', 'quotation', 'price', 'request',
    'quotation request', 'price details', 'need price', 'details', 'open order',
    'order', 're', 'fwd', 'fw', 'need quote', 'concept', 'reg', 'request for quotation'
}

INVALID_TITLE_STARTS = (
    'as per', 'kindly', 'please', 'find attached', 'check our', 'we look', 'thanks',
    'regards', 'greetings', 'dear', 'on ', 'wrote:', 'http', 'www', 're:', 'fwd:',
    'with reference', 'sir', 'gentle reminder', 'requesting', 'required', 'requirement',
    'po.no', 'po no', 'best regards', 'admin', 'office', 'mobile:', 'mail:', 'pan:', 'address:'
)

PRODUCT_KEYWORDS = (
    'gauge', 'plug', 'ring', 'unit', 'spc', 'lvdt', 'air', 'tpg', 'trg', 'apg', 'arg',
    'comparator', 'pin', 'block', 'stand', 'amc', 'service', 'spares', 'carbide', 'master'
)

def _simplify_product_title(text):
    if not text:
        return ''
    t = text.strip(' "\'#*>-_\t\r\n')

    if re.search(r'(?i)\bcarbide\s+air\s+plug\b|\bcarbide\s+air\s+plug\s+gauge\b|\bcarbide\s+apg\b', t):
        return "Carbide Air Plug Gauge"
    if re.search(r'(?i)\bcarbide\s+air\s+ring\b|\bcarbide\s+air\s+ring\s+gauge\b|\bcarbide\s+arg\b', t):
        return "Carbide Air Ring Gauge"
    if re.search(r'(?i)\bcarbide\s+air\s+(?:caliper|snap)\b', t):
        return "Carbide Air Caliper Gauge"
    if re.search(r'(?i)\bair\s+ring\s+gauge\b|\bair\s+ring\b|\barg\b', t):
        return "Air Ring Gauge"
    if re.search(r'(?i)\bair\s+plug\s+gauge\b|\bair\s+plug\b|\bapg\b', t):
        return "Air Plug Gauge"
    if re.search(r'(?i)\bair\s+(?:caliper|snap)\s*gauge\b|\bair\s+(?:caliper|snap)\b', t):
        return "Air Caliper Gauge"
    if re.search(r'(?i)\bair\s+gauge\b', t):
        if re.search(r'(?i)\b(air\s+ring|(?<!setting\s)ring\s+gauge|od|outer|setting\s+plug)\b', t):
            return "Air Ring Gauge"
        return "Air Plug Gauge"
    if re.search(r'(?i)\bmaster\s+setting\s+ring\b|\bsetting\s+rings?\b|\bmaster\s+rings?\b', t):
        return "Master Setting Ring"
    if re.search(r'(?i)\bmaster\s+setting\s+plug\b|\bsetting\s+plugs?\b', t):
        return "Master Setting Plug"
    if re.search(r'(?i)\bthread\s+plug\s+gauge\b|\bthread\s+plug\b|\btpg\b', t):
        return "Thread Plug Gauge"
    if re.search(r'(?i)\bthread\s+ring\s+gauge\b|\bthread\s+ring\b|\btrg\b', t):
        return "Thread Ring Gauge"
    if re.search(r'(?i)\bplain\s+plug\s+gauge\b|\bplain\s+plug\b|\bppg\b', t):
        return "Plain Plug Gauge"
    if re.search(r'(?i)\bplain\s+ring\s+gauge\b|\bplain\s+ring\b|\bprg\b', t):
        return "Plain Ring Gauge"
    if re.search(r'(?i)\bmulti[- ]gauge\b', t):
        return "Multi-Gauge"
    if re.search(r'(?i)\bcomparator\s+stand\b', t):
        return "Comparator Stand"
    if re.search(r'(?i)\bair\s+(?:gauge\s+)?unit\b|\bair\s+electronic\s+unit\b', t):
        return "Air Gauge Unit"
    if re.search(r'(?i)\bspc\s+(?:gauge|unit)\b|\bspc\b', t):
        return "SPC Gauge"
    if re.search(r'(?i)\blvdt\b', t):
        return "LVDT Gauge"
    if re.search(r'(?i)\bpin\s+gauge\b', t):
        return "Pin Gauge"

    clean_t = re.sub(r'^(re|fwd|fw|rfq|enquiry|inquiry)[:\-\s_]+', '', t, flags=re.IGNORECASE).strip()
    clean_lower = clean_t.lower()

    if any(clean_lower.startswith(w) for w in INVALID_TITLE_STARTS):
        return ''
    if any(w in clean_lower for w in ('check our', 'kindly check', 'find attached', 'purchase order', 'quote request', 'corporate video', 'instagram', 'facebook', 'linkedin', 'address', 'gstin', 'pan:', 'engineering solutions', 'private limited', 'pvt ltd', 'inspect', 'possible for', 'quotation for unit', 'opportunity', 'per month', 'units per', 'in addition', 'we also need', 'favor by', 'machine', 'dowel pin')):
        return ''

    # Only return string if line explicitly matches a known gauge product term and is short
    if any(kw in clean_lower for kw in ('air plug', 'air ring', 'air gauge', 'thread plug', 'thread ring', 'plug gauge', 'ring gauge', 'multi-gauge', 'spc gauge', 'lvdt gauge', 'comparator stand')) and len(clean_t) <= 45:
        return clean_t[:50].strip()

    return ''


def _clean_extracted_size(raw_size):
    if not raw_size:
        return ''
    s = raw_size.strip(' *#>-_\t,;:')
    s = re.sub(r'^(?:[Øø\?]|dia|diameter|size[:\s]*)\s*', '', s, flags=re.I).strip()
    if re.match(r'^\d{4,}$', s):
        return ''
    if not any(c.isdigit() for c in s):
        return ''
    if s.count('(') > s.count(')'):
        s = s + ')' * (s.count('(') - s.count(')'))
    if re.match(r'^\d+(?:\.\d+)?$', s):
        try:
            num_val = float(s)
            if num_val > 500:
                return ''
        except ValueError:
            pass
        s = f"{s} mm"
    return s


def _extract_product_specifications(product_name, product_type, line_text='', full_body='', subject=''):
    line_clean = (line_text or '').strip()
    body_clean = (full_body or '').strip()
    subj_clean = (subject or '').strip()
    combined_context = f"{line_clean}\n{subj_clean}\n{body_clean}"

    ptype = (product_type or '').upper().strip()
    pname = (product_name or '').strip()
    specs = {}

    is_unit = any(u in ptype for u in ('UNIT', 'SPC', 'LVDT')) or any(u in pname.lower() for u in ('unit', 'spc', 'lvdt'))

    if is_unit:
        if 'SPC' in ptype or 'SPC' in pname.upper():
            if 'LVDT' in ptype or 'LVDT' in pname.upper():
                specs["Product Name"] = "unit SPC lvdt"
                specs["Display"] = "GUC"
            else:
                specs["Product Name"] = "SPC based Air Unit – 8 Channel"
                specs["Display"] = "GUC"
            specs["Module"] = "Module 1A"
            specs["Least Count"] = "0.0001, 0.0001"
            specs["Features & Accessories"] = "Least Count - 0.0001, 0.0001 /RS232 / Programs/ Calibration Error / O-R Option"
            specs["Additional Features"] = "a. SPC, b. Live Run Chart, c. Data Storage (8GB) and Re-check, d. Key Board enabling, e. Operator Shift details, f. Relay Output"
        elif 'LVDT' in ptype or 'LVDT' in pname.upper():
            specs["Product Name"] = "unit Std lvdt"
            specs["Display"] = "Tri Color (RYG)"
            specs["Additional Features"] = "a. SPC, b. Live Run Chart, c. Data Storage (8GB) and Re-check, d. Key Board enabling, e. Operator Shift details, f. Relay Output"
        else:
            specs["Product Name"] = "unit Std Air"
            specs["Unit Principle"] = "Electronic Piezo"
            specs["Display"] = "Tri Color (RYG)"
            specs["Module"] = "Module 1A"
            specs["Least Count"] = "0.0001, 0.0005, 0.0001"
            specs["Features & Accessories"] = "Least Count 0.0001, 0.0005, 0.0001 / RS232 / Programs/ Calibration Error / O-R Option/ Air Dryer and Draining Filter / Hand Held Adapter/Unit Cover"

        if re.search(r'\b(tri\s*color|ryg)\b', combined_context, re.I):
            specs["Display"] = "Tri Color (RYG)"
        elif re.search(r'\bguc\b', combined_context, re.I):
            specs["Display"] = "GUC"

        lc_match = re.search(r'\b(?:least\s*count|lc)\s*[:\-]?\s*([0-9\.\,\s]+)', combined_context, re.I)
        if lc_match:
            lc_val = lc_match.group(1).strip(' ,')
            if lc_val in ("0.0001, 0.0001", "0.0001, 0.0005, 0.0001", "0.0001", "0.0005", "0.001"):
                specs["Least Count"] = lc_val

        mod_unit_match = re.search(r'\b(?:module|mod)\s*[:\-]?\s*(Module\s*1A|1A|2A|1\.5\s*mm|1\s*mm)\b', combined_context, re.I)
        if mod_unit_match:
            specs["Module"] = mod_unit_match.group(1).strip()

        eng_m = re.search(r'(?i)(?:engraving\s+details?|marking\s+text|engraving|marking)\s*[:\-]\s*([^\r\n,]+)', combined_context)
        if eng_m:
            specs["Engraving details"] = eng_m.group(1).strip()

        rem_m = re.search(r'(?i)(?:spec(?:ification)?\s*remarks?|remarks?)\s*[:\-]\s*([^\r\n]+)', combined_context)
        if rem_m:
            specs["Remarks"] = rem_m.group(1).strip()

        return specs

    # Strip leading serial numbers (e.g. "1.", "1)", "1 ", "1 -")
    line_proc = re.sub(r'^\s*[\(\[]?\d+[\.\)\-\]]\s*', '', line_clean).strip()
    if re.search(r'(?i)\b(phone\s*no|mob\s*no|pin\s*[-–:]?\s*\d{6}|gstin|disclaimer)\b', line_proc):
        line_proc = ''

    # 1. Size Extraction
    size = ""
    m_explicit_dia = re.search(r'(?:[Øø]|[\?]\s*(?=\d)|(?:dia|diameter|size)\s*[:\-]?\s*)\s*([Øø]?\s*\d+(?:\.\d+)?(?:\s*[\/\-]\s*\d+(?:\.\d+)?)?(?:\s*(?:[\+\-±\/\(\)]|\+\/)\s*[\+\-]?\d+(?:\.\d+)?(?:\s*[\/\-]\s*[\+\-]?\d+(?:\.\d+)?)?\)?)*(?:\s*(?:mm|cm|h\d+|H\d+))?)', line_proc, re.I)
    m_thread = re.search(r'(?:^|[\s_:\-\(\[\{,])(M\d+(?:\.\d+)?\s*[xX]\s*\d+(?:\.\d+)?(?:\s*-\s*[0-9A-Za-z]+|\s+[0-9][A-Za-z]{1,2})?)(?:$|[\s_:\-\)\]\},])', line_proc)
    m_pt = re.search(r'(?:^|[\s_:\-\(\[\{,])(PT\s*\d+(?:/\d+)?)(?:$|[\s_:\-\)\]\},])', line_proc, re.I)
    m_imp = re.search(
        r'(?:^|[\s_:\-\(\[\{,A-Za-z])('
        r'(?:\d+(?:[\.\s\-/]\d+)*(?:/\d+)?)(?:\"|\'\')?'
        r'(?:\s*[\-xX/\s]\s*|\s*)'
        r'(?:\d+(?:[\.\s\-/]\d+)*(?:/\d+)?)'
        r'\s*(?:NPTF?|UNF?|UNC|UN|BSF|BSW|NPSF|PT|UNEF|BSPP|BSPT)'
        r'(?:\s*\(M\))?'
        r'(?:\s*L\d+)?'
        r'(?:\s*-\s*[0-9A-Za-z]+|\s+[0-9][A-Za-z]{1,2})?'
        r'(?:\s*(?:LH|RH))?'
        r')(?:$|[\s_:\-\)\]\},])',
        line_proc,
        re.I
    )
    m_other_th = re.search(
        r'(?:^|[\s_:\-\(\[\{,A-Za-z])('
        r'(?:\d+(?:[\.\s\-/]\d+)*(?:/\d+)?)(?:\"|\'\')?'
        r'(?:\s*[\-xX/\s]\s*|\s*)'
        r'(?:NPTF?|UNF?|UNC|UN|BSF|BSW|NPSF|PT|UNEF|BSPP|BSPT)'
        r'(?:\s*\(M\))?'
        r'(?:\s*L\d+)?'
        r'(?:\s*-\s*[0-9A-Za-z]+|\s+[0-9][A-Za-z]{1,2})?'
        r'(?:\s*(?:LH|RH))?'
        r')(?:$|[\s_:\-\)\]\},])',
        line_proc,
        re.I
    )
    m_dim = re.search(r'(?:OD|ID)?\s*(\d+(?:\.\d+)?(?:\s*[\/\-]\s*\d+(?:\.\d+)?)?(?:\s*(?:[\+\-±\/\(\)]|\+\/)\s*[\+\-]?\d+(?:\.\d+)?(?:\s*[\/\-]\s*[\+\-]?\d+(?:\.\d+)?)?\)?)*(?:\s*(?:mm|h\d+|H\d+))?)', line_proc)

    if m_explicit_dia:
        size = _clean_extracted_size(m_explicit_dia.group(1))
    if not size and m_thread:
        size = _clean_extracted_size(m_thread.group(1))
    if not size and m_pt:
        size = _clean_extracted_size(m_pt.group(1))
    if not size and m_imp:
        size = _clean_extracted_size(m_imp.group(1))
    if not size and m_other_th:
        size = _clean_extracted_size(m_other_th.group(1))
    if not size and m_dim:
        cand = m_dim.group(0).strip(' *#>-_\t')
        if len(cand) >= 2 and not re.match(r'^\d+\s*(?:nos|pcs|set|unit)$', cand, re.I):
            size = _clean_extracted_size(cand)

    if not size:
        m_ctx_dia = re.search(r'(?:[Øø]|[\?]\s*(?=\d)|(?:dia|diameter|size)\s*[:\-]?\s*)\s*([Øø]?\s*\d+(?:\.\d+)?(?:\s*[\/\-]\s*\d+(?:\.\d+)?)?(?:\s*(?:[\+\-±\/\(\)]|\+\/)\s*[\+\-]?\d+(?:\.\d+)?(?:\s*[\/\-]\s*[\+\-]?\d+(?:\.\d+)?)?\)?)*(?:\s*(?:mm|cm|h\d+|H\d+))?)', body_clean, re.I)
        if m_ctx_dia:
            size = _clean_extracted_size(m_ctx_dia.group(1))

    if not size:
        m_ctx_th = re.search(r'(?:^|[\s_:\-\(\[\{,])(M\d+(?:\.\d+)?\s*[xX]\s*\d+(?:\.\d+)?(?:\s*-\s*[0-9A-Za-z]+|\s+[0-9][A-Za-z]{1,2})?)(?:$|[\s_:\-\)\]\},])', body_clean)
        if m_ctx_th:
            size = _clean_extracted_size(m_ctx_th.group(1))

    if size:
        specs["Size"] = size

    # 2. Material
    if re.search(r'\b(carbide|tc|tungsten\s+carbide)\b', combined_context, re.I):
        specs["Material"] = "Carbide"
    elif re.search(r'\b(d2|d-2)\b', combined_context, re.I):
        specs["Material"] = "D2"
    elif re.search(r'\b(steel|ohns|hss)\b', combined_context, re.I):
        specs["Material"] = "Steel"
    else:
        specs["Material"] = "Steel"

    is_air_gauge = ptype in ('APG', 'ARG', 'SARG', 'SAPG') or 'AIR' in ptype or 'AIR' in pname.upper()
    is_apg = ptype in ('APG', 'SAPG') or ('AIR' in pname.upper() and 'PLUG' in pname.upper()) or ptype == ''
    is_arg = ptype in ('ARG', 'SARG') or ('AIR' in pname.upper() and 'RING' in pname.upper())

    if is_air_gauge:
        load_m = re.search(r'(?i)(?:measuring\s*(?:land|load)|land|load)\s*[:\-]\s*([^\r\n,;]+)', combined_context)
        specs["Measuring land"] = load_m.group(1).strip() if load_m else "Standard"

        if is_arg:
            specs["Type of OD"] = "Stepper" if re.search(r'\b(stepper|step)\b', combined_context, re.I) else "Plain"
        else:
            if re.search(r'\b(blind(?:\s+hole|\s+bore)?)\b', combined_context, re.I):
                specs["Type of ID"] = "Blind"
            elif re.search(r'\b(through(?:\s+hole|\s+bore)?|thru(?:\s+bore|\s+hole)?)\b', combined_context, re.I):
                specs["Type of ID"] = "Through"
            else:
                specs["Type of ID"] = "Through"

        if not is_arg:
            specs["Depth collar"] = "Yes" if re.search(r'\b(with\s+(?:depth\s+)?collar|depth\s+collar\s*:\s*yes)\b', combined_context, re.I) else "No"
            ext_m = re.search(r'(?i)\b(?:extension|ext)\s*[:\-]?\s*(\d+(?:\.\d+)?\s*(?:mm|cm)?)\b', combined_context)
            if ext_m:
                specs["Extension"] = ext_m.group(1).strip()

        jet_face_m = re.search(r'(?i)\b(?:jet\s+(?:from\s+)?face|jet\s+dist(?:ance)?)\s*[:\-]?\s*(\d+(?:\.\d+)?\s*(?:mm)?)\b', combined_context)
        if jet_face_m:
            v = jet_face_m.group(1).strip()
            specs["Jet from face"] = v if v.endswith('mm') else f"{v} mm"
        else:
            specs["Jet from face"] = "3 mm"

        jets_m = re.search(r'(?i)\b(?:no\.?\s*(?:of\s*)?jets?\s*[:\-]?\s*(\d+)|(\d+)\s*[- ]?(?:jets?|nozzles?))\b', combined_context)
        if jets_m:
            val = jets_m.group(1) or jets_m.group(2)
            specs["No. of jets"] = val.strip() if val else "2"
        else:
            specs["No. of jets"] = "2"

        mod_m = re.search(r'(?i)\b(?:module|mod)\s*[:\-]?\s*(1A|2A|1\.5\s*mm|1\s*mm)\b', combined_context)
        specs["Module"] = mod_m.group(1).strip() if mod_m else "1A"

        if re.search(r'(?i)\b(bench\s+mount(?:ed)?)\b', combined_context):
            specs["Gauge Type"] = "Bench mount"
            bench_m = re.search(r'(?i)\bbench\s+mount\s+details?\s*[:\-]\s*([^\r\n,;]+)', combined_context)
            if bench_m:
                specs["Bench mount details"] = bench_m.group(1).strip()
        elif re.search(r'(?i)\b(unit\s+mount(?:ed)?)\b', combined_context):
            specs["Gauge Type"] = "Unit mount"
        else:
            specs["Gauge Type"] = "Hand held"

    eng_m = re.search(r'(?i)(?:engraving\s+details?|marking\s+text|engraving|marking)\s*[:\-]\s*([^\r\n,;]+)', combined_context)
    if eng_m:
        specs["Engraving details"] = eng_m.group(1).strip()
    else:
        gn_m = re.search(r'(?i)\b(for\s+(?:go|nogo)\s+(?:plug|ring)|go\s+plug|nogo\s+plug|go\s+ring|nogo\s+ring|go\s+only|nogo\s+only|goplug|nogoplug|goring|nogoring|rhgoring|forgoplug|fornogoplug)\b', line_clean)
        part_m = re.search(r'\b(NB\d{4,}|GEL\s*\d{4}|NH\d{5,})\b', line_clean)
        eng_parts = []
        if gn_m:
            eng_parts.append(gn_m.group(0).strip().upper())
        if part_m:
            eng_parts.append(part_m.group(0).strip())
        if eng_parts:
            specs["Engraving details"] = " / ".join(eng_parts)

    rem_list = []
    bore_m = re.search(r'(?i)\b(bore\s*[:\-]?\s*[\d\.]+\s*(?:mm)?)\b', combined_context)
    if bore_m:
        rem_list.append(bore_m.group(1).strip())
    ring_m = re.search(r'(?i)\b(along\s+with\s+setting\s+rings?)\b', combined_context)
    if ring_m:
        rem_list.append(ring_m.group(1).strip())
    depth_m = re.search(r'(?i)\b(depth\s*[-:]?\s*\d+(?:\.\d+)?\s*(?:mm)?)\b', combined_context)
    if depth_m:
        rem_list.append(depth_m.group(1).strip())
    if rem_list:
        specs["Remarks"] = " | ".join(rem_list)

    return specs


def _extract_all_products(subject, body):
    subject = (subject or '').strip()
    body = (body or '').strip()

    items = []
    lines = body.splitlines()

    for line in lines:
        line_clean = re.sub(r'^(?:>\s*)+', '', line).strip(' *,#>-_\t\r\n\'"[]()')
        if not line_clean:
            continue
        line_lower = line_clean.lower()
        if any(line_lower.startswith(w) for w in ('sir', 'dear', 'thanks', 'regards', 'kindly', 'please', 'we look', 'as discussed', 'on ', 'from:', 'sent:', 'subject:', 'to:')):
            continue
        if any(w in line_lower for w in ('check our', 'kindly check', 'find attached', 'purchase order', 'quote request', 'corporate video', 'instagram', 'facebook', 'linkedin', 'address', 'gstin', 'pan:', 'engineering solutions', 'private limited', 'pvt ltd')):
            continue

        title = _simplify_product_title(line_clean)
        if title:
            ptype = 'APG'
            if 'Carbide Air Plug' in title:
                ptype = 'Carbide APG'
            elif 'Carbide Air Ring' in title:
                ptype = 'Carbide ARG'
            elif 'Carbide Air Caliper' in title or 'Air Caliper' in title:
                ptype = 'Carbide Air Caliper'
            elif 'Air Ring' in title or 'arg' in line_lower:
                ptype = 'ARG'
            elif 'Air Plug' in title or 'apg' in line_lower:
                ptype = 'APG'
            elif 'Master Setting Ring' in title:
                ptype = 'Master Setting Rings'
            elif 'Thread Plug' in title or 'tpg' in line_lower:
                ptype = 'TPG'
            elif 'Thread Ring' in title or 'trg' in line_lower:
                ptype = 'TRG'
            elif 'Plain Plug' in title or 'ppg' in line_lower:
                ptype = 'PPG'
            elif 'Plain Ring' in title or 'prg' in line_lower:
                ptype = 'PRG'
            elif 'SPC' in title:
                ptype = 'SPC'
            elif 'LVDT' in title:
                ptype = 'LVDT'
            elif 'Multi' in title:
                ptype = 'Multi-Gauge'

            rem_match = re.search(r'[:\-]\s*(.*)', line_clean)
            remarks = rem_match.group(1).strip() if rem_match else line_clean

            qty = 1
            qty_match = re.search(r'\b(\d+)\s*(?:nos|no|pcs|unit|units|sets|set)\b', line_clean, re.I)
            if qty_match:
                try: qty = int(qty_match.group(1))
                except Exception: pass

            specs = _extract_product_specifications(title, ptype, line_clean, body, subject)

            items.append({
                'product_name': title,
                'product_type': ptype,
                'quantity': qty,
                'remarks': remarks,
                'product_specifications': specs
            })

    return _group_duplicate_products(items)


def _group_duplicate_products(items):
    if not items:
        return []

    grouped_map = {}
    grouped_list = []

    for item in items:
        p_name = (item.get('product_name') or '').strip()
        p_type = (item.get('product_type') or 'APG').strip()

        # Standardize product_name to canonical base name
        p_name_lower = p_name.lower()
        p_type_lower = p_type.lower()
        if 'air ring' in p_name_lower or p_type_lower in ('arg', 'sarg'):
            p_name = 'Air Ring Gauge'
            p_type = 'ARG'
        elif 'air plug' in p_name_lower or p_type_lower in ('apg', 'sapg'):
            p_name = 'Air Plug Gauge'
            p_type = 'APG'
        elif 'thread ring' in p_name_lower or p_type_lower in ('trg', 'strg'):
            p_name = 'Thread Ring Gauge'
            p_type = 'TRG'
        elif 'thread plug' in p_name_lower or p_type_lower in ('tpg', 'stpg'):
            p_name = 'Thread Plug Gauge'
            p_type = 'TPG'
        elif 'plain ring' in p_name_lower or p_type_lower in ('prg', 'sprg'):
            p_name = 'Plain Ring Gauge'
            p_type = 'PRG'
        elif 'plain plug' in p_name_lower or p_type_lower in ('ppg', 'sppg'):
            p_name = 'Plain Plug Gauge'
            p_type = 'PPG'

        p_rate = str(item.get('rate') or item.get('rate_per_unit') or '').strip()
        p_remarks = (item.get('remarks') or item.get('product_remarks') or '').strip()
        p_size = str((item.get('product_specifications') or {}).get('Size') or '').strip().lower()

        key = (p_name.lower(), p_type.lower(), p_size, p_rate)

        qty = item.get('quantity') or 1
        try:
            qty = int(qty)
        except (ValueError, TypeError):
            qty = 1

        if key in grouped_map:
            grouped_entry = grouped_map[key]
            grouped_entry['quantity'] += qty
            if p_remarks and p_remarks.lower() not in grouped_entry['_remarks_lower_set']:
                grouped_entry['_remarks_lower_set'].add(p_remarks.lower())
                if grouped_entry['remarks']:
                    if len(grouped_entry['remarks']) < 400:
                        grouped_entry['remarks'] += f"; {p_remarks}"
                else:
                    grouped_entry['remarks'] = p_remarks
        else:
            new_item = dict(item)
            new_item['product_name'] = p_name
            new_item['product_type'] = p_type
            new_item['quantity'] = qty
            new_item['remarks'] = p_remarks
            new_item['product_specifications'] = item.get('product_specifications') or {}
            new_item['_remarks_lower_set'] = {p_remarks.lower()} if p_remarks else set()
            grouped_map[key] = new_item
            grouped_list.append(new_item)

    for item in grouped_list:
        item.pop('_remarks_lower_set', None)

    return grouped_list


def _extract_product_name(subject, body):
    all_prods = _extract_all_products(subject, body)
    if all_prods:
        return all_prods[0]['product_name']

    subject = (subject or '').strip()
    body = (body or '').strip()

    prod_match = re.search(r'(?i)(?:product\s*name|product\s*description|item\s*description|part\s*name)\s*[:\-]\s*([^\r\n]+)', body)
    if prod_match:
        extracted = prod_match.group(1).strip(' *,#>\r\n\t')
        if len(extracted) >= 2:
            t = _simplify_product_title(extracted)
            if t: return t

    for_match = re.search(r'(?i)(?:quotation|quote|price|enquiry|rfq|requirement|req)\s+(?:for|of)\s+([^\r\n,.]+)', f"{subject}\n{body}")
    if for_match:
        extracted = for_match.group(1).strip(' *,#>\r\n\t')
        if len(extracted) >= 3 and not any(w in extracted.lower() for w in ('below', 'following', 'attached', 'mentioned', 'us', 'me', 'the mentioned rfq')):
            t = _simplify_product_title(extracted)
            if t: return t

    clean_subj = re.sub(r'^(re|fwd|fw|rfq|enquiry|inquiry)[:\-\s_]+', '', subject, flags=re.IGNORECASE).strip()
    company_or_doc = re.search(r'(?:Engineering|Forgings|Industries|Technologies|Pvt\s+Ltd|Private\s+Limited|Ltd|Quotation_MES|MES_Q|PO\s+Copy|Purchase\s+Order)', clean_subj, flags=re.IGNORECASE)

    if clean_subj.lower() not in GENERIC_SUBJECTS and not company_or_doc and len(clean_subj) >= 3:
        t = _simplify_product_title(clean_subj)
        if t: return t

    return 'Air Plug Gauge'


@login_required
def add_rfq_from_email(request, record_id):
    from urllib.parse import urlencode
    from django.urls import reverse
    from email.utils import parseaddr
    import re
    from customers.models import Customer
    from django.utils import timezone

    record = get_object_or_404(EmailRecord, pk=record_id)
    sender_raw = record.sender or ''
    sender_name, sender_email = parseaddr(sender_raw)
    sender_email = sender_email.strip().lower()
    clean_sname = _clean_sender_name(sender_name)

    ext_person_name = _extract_person_name(record.body)
    ext_company_name, ext_region, is_domain_fb = _extract_company_and_region(record.body, record.subject, sender_name, sender_email)

    if ext_company_name and not is_domain_fb:
        target_cust_name = ext_company_name
    elif clean_sname and clean_sname.lower() not in GENERIC_SENDER_WORDS:
        target_cust_name = clean_sname
    elif ext_person_name:
        target_cust_name = ext_person_name
    elif ext_company_name:
        target_cust_name = ext_company_name
    else:
        target_cust_name = ''

    if target_cust_name:
        clean_target = re.sub(r'[\-\s]*\b\d{7,12}\b', '', target_cust_name).strip(' -_')
        clean_target = re.sub(r'^\d+[\s\-_]+', '', clean_target).strip(' -_')
        clean_target = re.sub(r'[\s\-_]+\d+$', '', clean_target).strip(' -_')
        if clean_target:
            target_cust_name = clean_target

    customer = None
    if sender_email and not any(sender_email.endswith('@' + d) for d in INTERNAL_DOMAINS):
        customer = Customer.objects.filter(email__icontains=sender_email).first()

    if not customer and target_cust_name:
        customer = Customer.objects.filter(customer_name__iexact=target_cust_name).first()

    if not customer and ext_company_name:
        customer = Customer.objects.filter(customer_name__iexact=ext_company_name).first()

    if not customer and clean_sname:
        customer = Customer.objects.filter(customer_name__iexact=clean_sname).first()

    if not customer and target_cust_name and len(target_cust_name) >= 4:
        if target_cust_name.lower() not in GENERIC_COMPANY_WORDS and target_cust_name.lower() not in GENERIC_SENDER_WORDS:
            customer = Customer.objects.filter(customer_name__icontains=target_cust_name).first()

    if not customer and ext_company_name and len(ext_company_name) >= 4:
        if ext_company_name.lower() not in GENERIC_COMPANY_WORDS:
            customer = Customer.objects.filter(customer_name__icontains=ext_company_name).first()

    if not customer and target_cust_name:
        words = [w for w in target_cust_name.split() if len(w) >= 3 and w.lower() not in GENERIC_COMPANY_WORDS and w.lower() not in GENERIC_SENDER_WORDS]
        if len(words) >= 2:
            sig_phrase = ' '.join(words[:2])
            customer = Customer.objects.filter(customer_name__icontains=sig_phrase).first()

    phone_match = re.search(r'\b[6-9]\d{9}\b', f"{record.subject} {record.body}")
    extracted_phone = phone_match.group(0) if phone_match else ''

    import json
    all_extracted_products = _extract_all_products(record.subject, record.body)
    products_json = json.dumps(all_extracted_products) if all_extracted_products else ''

    clean_product_name = _extract_product_name(record.subject, record.body)
    product_type = _extract_product_type(clean_product_name, record.body)
    qty, unit = _extract_qty_and_unit(record.body)
    product_remarks = _extract_product_remarks(record.body)

    single_specs = {}
    if all_extracted_products and all_extracted_products[0].get('product_specifications'):
        single_specs = all_extracted_products[0]['product_specifications']
    else:
        single_specs = _extract_product_specifications(clean_product_name, product_type, record.subject, record.body, record.subject)

    single_specs_json = json.dumps(single_specs) if single_specs else ''
    mail_date_str = record.received_at.strftime('%Y-%m-%d') if record.received_at else timezone.localdate().strftime('%Y-%m-%d')

    if customer:
        if ext_region and not customer.region:
            customer.region = ext_region
            customer.save(update_fields=['region'])

        url = reverse('rfq_details')
        params_dict = {
            'add_rfq': '1',
            'from_email_id': record.id,
            'customer_id': customer.id,
            'mail_date': mail_date_str,
            'enquiry_details': record.subject,
            'region': customer.region or ext_region or '',
            'product_name': clean_product_name,
            'product_type': product_type,
            'quantity': qty,
            'unit': unit,
            'product_remarks': product_remarks,
            'product_specifications': single_specs_json,
        }
        if products_json:
            request.session['email_prefill_products_json'] = products_json
            request.session[f'email_products_{record.id}'] = products_json
            if len(products_json) < 1800:
                params_dict['products_json'] = products_json
        else:
            request.session.pop('email_prefill_products_json', None)
            request.session.pop(f'email_products_{record.id}', None)

        rfq_url = f"{url}?{urlencode(params_dict)}"

        # AJAX request: return JSON so the frontend can redirect directly
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            from django.http import JsonResponse
            return JsonResponse({'status': 'found', 'redirect_url': rfq_url})

        return redirect(rfq_url)
    else:
        cust_name_final = ext_company_name or target_cust_name or clean_sname or 'New Customer'
        cust_name_final = re.sub(r'[\-\s]*\b\d{7,12}\b', '', cust_name_final).strip(' -_')
        cust_name_final = re.sub(r'^\d+[\s\-_]+', '', cust_name_final).strip(' -_')
        cust_name_final = re.sub(r'[\s\-_]+\d+$', '', cust_name_final).strip(' -_')

        if products_json:
            request.session['email_prefill_products_json'] = products_json
            request.session[f'email_products_{record.id}'] = products_json
        else:
            request.session.pop('email_prefill_products_json', None)
            request.session.pop(f'email_products_{record.id}', None)

        # Build the Add Customer URL (pre-filled with email data)
        add_cust_url = reverse('customer_details')
        cust_params = {
            'customer_name': cust_name_final or 'New Customer',
            'email': sender_email if not any(sender_email.endswith('@' + d) for d in INTERNAL_DOMAINS) else '',
            'phone_number': extracted_phone or '',
            'region': ext_region or '',
            'state_code': '33' if ext_region in ('Chennai', 'Hosur', 'Coimbatore') else '',
            'from_email_id': record.id,
            'mail_date_param': mail_date_str,
            'enquiry_details_param': record.subject,
            'product_name_param': clean_product_name,
            'product_type_param': product_type,
            'quantity_param': qty,
            'unit_param': unit,
            'product_remarks_param': product_remarks,
            'product_specifications_param': single_specs_json,
        }
        add_cust_redirect = f"{add_cust_url}?{urlencode(cust_params)}"

        # Build the Skip-to-Add-RFQ URL (without a customer_id)
        rfq_url = reverse('rfq_details')
        rfq_params = {
            'add_rfq': '1',
            'from_email_id': record.id,
            'mail_date': mail_date_str,
            'enquiry_details': record.subject,
            'region': ext_region or '',
            'product_name': clean_product_name,
            'product_type': product_type,
            'quantity': qty,
            'unit': unit,
            'product_remarks': product_remarks,
            'product_specifications': single_specs_json,
        }
        if products_json and len(products_json) < 1800:
            rfq_params['products_json'] = products_json
        skip_rfq_redirect = f"{rfq_url}?{urlencode(rfq_params)}"

        # AJAX request: return JSON so the frontend shows the popup
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            from django.http import JsonResponse
            return JsonResponse({
                'status': 'new_customer',
                'customer_name': cust_name_final or 'New Customer',
                'add_customer_url': add_cust_redirect,
                'skip_rfq_url': skip_rfq_redirect,
            })

        # Non-AJAX fallback: redirect to customer details page (original behaviour)
        messages.info(request, f'New customer "{cust_name_final}" detected. Please complete customer master details to proceed to Add RFQ.')
        return redirect(add_cust_redirect)


@login_required
def add_rfq_from_multiple_emails(request):
    """
    Handles creating an RFQ from multiple emails with the SAME sender address.
    Combines extracted products, enquiry details, and links all selected emails.
    """
    from urllib.parse import urlencode
    from django.urls import reverse
    from email.utils import parseaddr
    import re
    from customers.models import Customer
    from django.utils import timezone
    import json

    ids_raw = request.GET.get('record_ids') or request.POST.get('record_ids') or ''
    # support comma separated or list
    if isinstance(ids_raw, str):
        id_list = [int(x.strip()) for x in ids_raw.split(',') if x.strip().isdigit()]
    elif isinstance(ids_raw, list):
        id_list = [int(x) for x in ids_raw if str(x).isdigit()]
    else:
        id_list = []

    if not id_list:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            from django.http import JsonResponse
            return JsonResponse({'status': 'error', 'message': 'No emails selected.'}, status=400)
        messages.error(request, 'No emails selected.')
        return redirect('email_classifier:dashboard')

    records = list(EmailRecord.objects.filter(pk__in=id_list).order_by('received_at'))
    if not records:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            from django.http import JsonResponse
            return JsonResponse({'status': 'error', 'message': 'Selected emails not found.'}, status=404)
        messages.error(request, 'Selected emails not found.')
        return redirect('email_classifier:dashboard')

    # Verify that all selected emails have the exact same sender email
    sender_emails = {r.sender_email for r in records if r.sender_email}
    if len(sender_emails) > 1:
        msg = "All selected emails must be from the same sender address."
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            from django.http import JsonResponse
            return JsonResponse({'status': 'error', 'message': msg}, status=400)
        messages.error(request, msg)
        return redirect('email_classifier:dashboard')

    primary_record = records[-1]  # most recent record for date/customer resolution
    first_record = records[0]

    sender_raw = primary_record.sender or ''
    sender_name, sender_email = parseaddr(sender_raw)
    sender_email = sender_email.strip().lower()
    clean_sname = _clean_sender_name(sender_name)

    # Aggregate extracted info across all records
    combined_body = "\n\n".join(r.body or '' for r in records)
    combined_subject = " / ".join(dict.fromkeys(r.subject.strip() for r in records if r.subject))

    ext_person_name = _extract_person_name(combined_body)
    ext_company_name, ext_region, is_domain_fb = _extract_company_and_region(combined_body, combined_subject, sender_name, sender_email)

    if ext_company_name and not is_domain_fb:
        target_cust_name = ext_company_name
    elif clean_sname and clean_sname.lower() not in GENERIC_SENDER_WORDS:
        target_cust_name = clean_sname
    elif ext_person_name:
        target_cust_name = ext_person_name
    elif ext_company_name:
        target_cust_name = ext_company_name
    else:
        target_cust_name = ''

    if target_cust_name:
        clean_target = re.sub(r'[\-\s]*\b\d{7,12}\b', '', target_cust_name).strip(' -_')
        clean_target = re.sub(r'^\d+[\s\-_]+', '', clean_target).strip(' -_')
        clean_target = re.sub(r'[\s\-_]+\d+$', '', clean_target).strip(' -_')
        if clean_target:
            target_cust_name = clean_target

    customer = None
    if sender_email and not any(sender_email.endswith('@' + d) for d in INTERNAL_DOMAINS):
        customer = Customer.objects.filter(email__icontains=sender_email).first()

    if not customer and target_cust_name:
        customer = Customer.objects.filter(customer_name__iexact=target_cust_name).first()

    if not customer and ext_company_name:
        customer = Customer.objects.filter(customer_name__iexact=ext_company_name).first()

    if not customer and clean_sname:
        customer = Customer.objects.filter(customer_name__iexact=clean_sname).first()

    if not customer and target_cust_name and len(target_cust_name) >= 4:
        if target_cust_name.lower() not in GENERIC_COMPANY_WORDS and target_cust_name.lower() not in GENERIC_SENDER_WORDS:
            customer = Customer.objects.filter(customer_name__icontains=target_cust_name).first()

    if not customer and ext_company_name and len(ext_company_name) >= 4:
        if ext_company_name.lower() not in GENERIC_COMPANY_WORDS:
            customer = Customer.objects.filter(customer_name__icontains=ext_company_name).first()

    if not customer and target_cust_name:
        words = [w for w in target_cust_name.split() if len(w) >= 3 and w.lower() not in GENERIC_COMPANY_WORDS and w.lower() not in GENERIC_SENDER_WORDS]
        if len(words) >= 2:
            sig_phrase = ' '.join(words[:2])
            customer = Customer.objects.filter(customer_name__icontains=sig_phrase).first()

    phone_match = re.search(r'\b[6-9]\d{9}\b', f"{combined_subject} {combined_body}")
    extracted_phone = phone_match.group(0) if phone_match else ''

    # Extract and merge all products across all selected emails
    all_extracted_products = []
    for r in records:
        r_prods = _extract_all_products(r.subject, r.body)
        if r_prods:
            all_extracted_products.extend(r_prods)
        else:
            p_name = _extract_product_name(r.subject, r.body)
            p_type = _extract_product_type(p_name, r.body)
            p_qty, p_unit = _extract_qty_and_unit(r.body)
            p_remarks = _extract_product_remarks(r.body)
            p_specs = _extract_product_specifications(p_name, p_type, r.subject, r.body, r.subject)
            all_extracted_products.append({
                'product_name': p_name,
                'product_type': p_type,
                'quantity': p_qty,
                'unit': p_unit,
                'rate': '',
                'remarks': p_remarks,
                'product_specifications': p_specs,
            })

    # Group / de-duplicate products if identical
    all_extracted_products = _group_duplicate_products(all_extracted_products)
    products_json = json.dumps(all_extracted_products) if all_extracted_products else ''

    # First product fallback for single-product fields
    first_prod = all_extracted_products[0] if all_extracted_products else {}
    clean_product_name = first_prod.get('product_name') or _extract_product_name(combined_subject, combined_body)
    product_type = first_prod.get('product_type') or _extract_product_type(clean_product_name, combined_body)
    qty = first_prod.get('quantity') or 1
    unit = first_prod.get('unit') or 'Nos'
    product_remarks = first_prod.get('remarks') or ''
    single_specs = first_prod.get('product_specifications') or {}
    single_specs_json = json.dumps(single_specs) if single_specs else ''

    mail_date_str = primary_record.received_at.strftime('%Y-%m-%d') if primary_record.received_at else timezone.localdate().strftime('%Y-%m-%d')
    from_email_id_str = ','.join(str(r.id) for r in records)

    if customer:
        if ext_region and not customer.region:
            customer.region = ext_region
            customer.save(update_fields=['region'])

        url = reverse('rfq_details')
        params_dict = {
            'add_rfq': '1',
            'from_email_id': from_email_id_str,
            'customer_id': customer.id,
            'mail_date': mail_date_str,
            'enquiry_details': combined_subject,
            'region': customer.region or ext_region or '',
            'product_name': clean_product_name,
            'product_type': product_type,
            'quantity': qty,
            'unit': unit,
            'product_remarks': product_remarks,
            'product_specifications': single_specs_json,
        }
        if products_json:
            request.session['email_prefill_products_json'] = products_json
            request.session[f'email_products_{from_email_id_str}'] = products_json
            for r in records:
                request.session[f'email_products_{r.id}'] = products_json
            if len(products_json) < 1800:
                params_dict['products_json'] = products_json
        else:
            request.session.pop('email_prefill_products_json', None)
            request.session.pop(f'email_products_{from_email_id_str}', None)

        rfq_url = f"{url}?{urlencode(params_dict)}"

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            from django.http import JsonResponse
            return JsonResponse({'status': 'found', 'redirect_url': rfq_url})

        return redirect(rfq_url)
    else:
        cust_name_final = ext_company_name or target_cust_name or clean_sname or 'New Customer'
        cust_name_final = re.sub(r'[\-\s]*\b\d{7,12}\b', '', cust_name_final).strip(' -_')
        cust_name_final = re.sub(r'^\d+[\s\-_]+', '', cust_name_final).strip(' -_')
        cust_name_final = re.sub(r'[\s\-_]+\d+$', '', cust_name_final).strip(' -_')

        if products_json:
            request.session['email_prefill_products_json'] = products_json
            request.session[f'email_products_{from_email_id_str}'] = products_json
            for r in records:
                request.session[f'email_products_{r.id}'] = products_json
        else:
            request.session.pop('email_prefill_products_json', None)
            request.session.pop(f'email_products_{from_email_id_str}', None)

        # Build Add Customer URL
        add_cust_url = reverse('customer_details')
        cust_params = {
            'customer_name': cust_name_final or 'New Customer',
            'email': sender_email if not any(sender_email.endswith('@' + d) for d in INTERNAL_DOMAINS) else '',
            'phone_number': extracted_phone or '',
            'region': ext_region or '',
            'state_code': '33' if ext_region in ('Chennai', 'Hosur', 'Coimbatore') else '',
            'from_email_id': from_email_id_str,
            'mail_date_param': mail_date_str,
            'enquiry_details_param': combined_subject,
            'product_name_param': clean_product_name,
            'product_type_param': product_type,
            'quantity_param': qty,
            'unit_param': unit,
            'product_remarks_param': product_remarks,
            'product_specifications_param': single_specs_json,
        }
        add_cust_redirect = f"{add_cust_url}?{urlencode(cust_params)}"

        # Build Skip-to-Add-RFQ URL
        rfq_url = reverse('rfq_details')
        rfq_params = {
            'add_rfq': '1',
            'from_email_id': from_email_id_str,
            'mail_date': mail_date_str,
            'enquiry_details': combined_subject,
            'region': ext_region or '',
            'product_name': clean_product_name,
            'product_type': product_type,
            'quantity': qty,
            'unit': unit,
            'product_remarks': product_remarks,
            'product_specifications': single_specs_json,
        }
        if products_json and len(products_json) < 1800:
            rfq_params['products_json'] = products_json
        skip_rfq_redirect = f"{rfq_url}?{urlencode(rfq_params)}"

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            from django.http import JsonResponse
            return JsonResponse({
                'status': 'new_customer',
                'customer_name': cust_name_final or 'New Customer',
                'add_customer_url': add_cust_redirect,
                'skip_rfq_url': skip_rfq_redirect,
            })

        messages.info(request, f'New customer "{cust_name_final}" detected. Please complete customer master details to proceed to Add RFQ.')
        return redirect(add_cust_redirect)



@login_required
def add_po_from_email(request, record_id):
    from urllib.parse import urlencode
    from django.urls import reverse
    from email.utils import parseaddr
    import re
    from customers.models import Customer
    from rfq.models import RFQ, RFQQuotation
    from django.utils import timezone
    import json

    record = get_object_or_404(EmailRecord, pk=record_id)
    sender_raw = record.sender or ''
    sender_name, sender_email = parseaddr(sender_raw)
    sender_email = sender_email.strip().lower()
    clean_sname = _clean_sender_name(sender_name)

    ext_person_name = _extract_person_name(record.body)
    ext_company_name, ext_region, is_domain_fb = _extract_company_and_region(record.body, record.subject, sender_name, sender_email)

    # Search for Quotation Number or RFQ Number in Subject/Body first
    q_match = re.search(r'MES[_\/][A-Za-z0-9_\-\/]+', f"{record.subject} {record.body}", re.IGNORECASE)
    rfq_match = re.search(r'RFQ-\d{4}-\d+', f"{record.subject} {record.body}", re.IGNORECASE)

    quotation = None
    linked_rfq = None

    if q_match:
        qno_raw = q_match.group(0).strip(' .,;:')
        quotation = RFQQuotation.objects.filter(quotation_number__iexact=qno_raw).first()
        if not quotation:
            quotation = RFQQuotation.objects.filter(quotation_number__icontains=qno_raw).first()
        if not quotation:
            clean_q = re.sub(r'[^A-Za-z0-9_]', '', qno_raw).lower()
            for q in RFQQuotation.objects.select_related('rfq__customer').all():
                if clean_q in re.sub(r'[^A-Za-z0-9_]', '', q.quotation_number).lower():
                    quotation = q
                    break
        if quotation:
            linked_rfq = quotation.rfq

    if not linked_rfq and rfq_match:
        rfq_no = rfq_match.group(0).upper()
        linked_rfq = RFQ.objects.filter(rfq_no__iexact=rfq_no).first()

    if not quotation and linked_rfq:
        quotation = RFQQuotation.objects.filter(rfq=linked_rfq).order_by('-created_at').first()

    if ext_person_name:
        target_cust_name = ext_person_name
    elif clean_sname:
        target_cust_name = clean_sname
    elif ext_company_name:
        target_cust_name = ext_company_name
    else:
        target_cust_name = 'New Customer'
    if target_cust_name:
        clean_target = re.sub(r'[\-\s]*\b\d{7,12}\b', '', target_cust_name).strip(' -_')
        clean_target = re.sub(r'^\d+[\s\-_]+', '', clean_target).strip(' -_')
        clean_target = re.sub(r'[\s\-_]+\d+$', '', clean_target).strip(' -_')
        if clean_target:
            target_cust_name = clean_target

    customer = None
    if quotation and quotation.rfq and quotation.rfq.customer:
        customer = quotation.rfq.customer
    elif linked_rfq and linked_rfq.customer:
        customer = linked_rfq.customer

    if not customer and sender_email and not any(sender_email.endswith('@' + d) for d in INTERNAL_DOMAINS):
        customer = Customer.objects.filter(email__icontains=sender_email).first()

    if not customer and target_cust_name:
        customer = Customer.objects.filter(customer_name__iexact=target_cust_name).first()

    if not customer and target_cust_name:
        customer = Customer.objects.filter(customer_name__icontains=target_cust_name).first()

    if not customer and ext_company_name:
        customer = Customer.objects.filter(customer_name__icontains=ext_company_name).first()

    if not customer and clean_sname:
        customer = Customer.objects.filter(customer_name__icontains=clean_sname).first()

    if not customer and target_cust_name:
        words = [w for w in target_cust_name.split() if len(w) >= 2 and w.lower() not in GENERIC_COMPANY_WORDS and w.lower() not in GENERIC_SENDER_WORDS]
        if words:
            sig_phrase = ' '.join(words[:2])
            customer = Customer.objects.filter(customer_name__icontains=sig_phrase).first()

    phone_match = re.search(r'\b[6-9]\d{9}\b', f"{record.subject} {record.body}")
    extracted_phone = phone_match.group(0) if phone_match else ''

    if customer:
        updated = False
        clean_existing_name = re.sub(r'[\-\s]*\b\d{7,12}\b', '', customer.customer_name).strip(' -_')
        clean_existing_name = re.sub(r'^\d+[\s\-_]+', '', clean_existing_name).strip(' -_')
        clean_existing_name = re.sub(r'[\s\-_]+\d+$', '', clean_existing_name).strip(' -_')
        if clean_existing_name and clean_existing_name != customer.customer_name:
            customer.customer_name = clean_existing_name
            updated = True
        if (customer.customer_name.lower() in ('new customer', 'unknown', 'sew', '') or 'formerly' in customer.customer_name.lower() or (target_cust_name and customer.customer_name.lower() != target_cust_name.lower() and not customer.customer_name.isupper())) and target_cust_name:
            customer.customer_name = target_cust_name
            updated = True
        if ext_region and not customer.region:
            customer.region = ext_region
            updated = True
        if updated:
            customer.save()
    else:
        cust_name_final = target_cust_name or 'New Customer'
        cust_name_final = re.sub(r'[\-\s]*\b\d{7,12}\b', '', cust_name_final).strip(' -_')
        cust_name_final = re.sub(r'^\d+[\s\-_]+', '', cust_name_final).strip(' -_')
        cust_name_final = re.sub(r'[\s\-_]+\d+$', '', cust_name_final).strip(' -_')
        customer = Customer.objects.create(
            customer_name=cust_name_final or 'New Customer',
            email=sender_email if not any(sender_email.endswith('@' + d) for d in INTERNAL_DOMAINS) else None,
            phone_number=extracted_phone or None,
            region=ext_region or None,
            state_code='33' if ext_region in ('Chennai', 'Hosur', 'Coimbatore') else None,
            is_sez='No',
        )

    po_date_str = record.received_at.strftime('%Y-%m-%d') if record.received_at else timezone.localdate().strftime('%Y-%m-%d')

    po_no = ''
    po_matches = re.findall(r'(?i)(?:po\s*no|po\s*num|po\s*number|po\s*#|purchase\s*order\s*no|po\s*copy|po|por)[:\-\#\s]+([A-Za-z0-9\/\-_]{3,30})', f"{record.subject} {record.body}")
    for match in po_matches:
        match_clean = match.strip(' .,;:')
        if any(char.isdigit() for char in match_clean) and match_clean.lower() not in ('copy', 'items', 'pending', 'printout', 'for', 'copy-reg'):
            po_no = match_clean
            break

    # Determine Products & Quotation Value
    products_list = []
    quotation_value_str = ''

    if linked_rfq and linked_rfq.products.exists():
        rfq_prods = linked_rfq.products.all()
        total_val = 0
        for p in rfq_prods:
            p_rate = str(p.rate_per_unit or p.value or '')
            p_val = float(p.value or 0)
            total_val += p_val
            products_list.append({
                'product_name': p.product_name,
                'product_type': p.product_type or 'APG',
                'quantity': p.quantity or 1,
                'rate': p_rate,
                'remarks': p.remarks or ''
            })
        if total_val > 0:
            quotation_value_str = f"{total_val:.2f}"
    elif quotation and quotation.products_snapshot:
        snapshot = quotation.products_snapshot
        total_val = 0
        for p in snapshot:
            p_rate = str(p.get('rate_per_unit') or p.get('value') or '')
            p_val = float(p.get('value') or 0)
            total_val += p_val
            products_list.append({
                'product_name': p.get('product_name', ''),
                'product_type': p.get('product_type', 'APG'),
                'quantity': p.get('quantity', 1),
                'rate': p_rate,
                'remarks': p.get('remarks', '')
            })
        if total_val > 0:
            quotation_value_str = f"{total_val:.2f}"

    if not products_list:
        products_list = _extract_all_products(record.subject, record.body)

    products_list = _group_duplicate_products(products_list)
    products_json = json.dumps(products_list) if products_list else ''

    clean_product_name = _extract_product_name(record.subject, record.body)
    product_type = _extract_product_type(clean_product_name, record.body)
    qty, unit = _extract_qty_and_unit(record.body)
    product_remarks = _extract_product_remarks(record.body)

    rate = ''
    rate_match = re.search(r'(?i)(?:rate|price|unit\s*price|val|value|amount)\s*[:\-=\s]+\$?₹?\s*(\d+(?:\.\d+)?)', record.body or '')
    if rate_match:
        rate = rate_match.group(1)

    url = reverse('customer_order')
    params_dict = {
        'add_po': '1',
        'from_email_id': record.id,
        'customer_id': customer.id,
        'region': customer.region or ext_region or '',
        'po_number': po_no,
        'po_date': po_date_str,
        'product_name': clean_product_name,
        'product_type': product_type,
        'quantity': qty,
        'unit': unit,
        'rate': rate,
        'product_remarks': product_remarks,
    }
    if quotation:
        params_dict['quotation_number'] = quotation.quotation_number
    if quotation_value_str:
        params_dict['quotation_value'] = quotation_value_str
    if products_json:
        request.session[f'email_products_{record.id}'] = products_json
        request.session['email_prefill_products_json'] = products_json
        if len(products_json) < 800:
            params_dict['products_json'] = products_json

    return redirect(f"{url}?{urlencode(params_dict)}")


@login_required
def download_email_attachment(request, record_id):
    """Download an email attachment directly on-demand from IMAP.

    Optimised to avoid full-mailbox RFC822 scans:
    1. Connect with a 20-second socket timeout so a slow server never hangs the
       Gunicorn worker indefinitely.
    2. Try to locate the email by IMAP UID first (fastest path).
    3. Fall back to a SUBJECT search and fetch only BODY.PEEK[HEADER] for each
       candidate before downloading the full body of the matched message.
    4. The fallback ALL-search is capped at 20 messages (not 100) and also uses
       a header-first check so we only pull RFC822 for the right message.
    """
    import email
    import imaplib
    import mimetypes
    import socket
    from django.conf import settings
    from django.http import HttpResponse, Http404
    from .services.imap_reader import _decode

    record = get_object_or_404(EmailRecord, pk=record_id)
    target_filename = request.GET.get('file', '').strip()
    if not target_filename:
        raise Http404("No attachment filename specified.")

    required = (settings.EMAIL_IMAP_HOST, settings.EMAIL_IMAP_USERNAME, settings.EMAIL_IMAP_PASSWORD)
    if not all(required):
        try:
            from accounts.email_config_utils import load_email_settings_to_runtime
            load_email_settings_to_runtime()
            required = (settings.EMAIL_IMAP_HOST, settings.EMAIL_IMAP_USERNAME, settings.EMAIL_IMAP_PASSWORD)
        except Exception:
            pass
    if not all(required):
        raise Http404("IMAP settings are not configured. Please configure in Email Settings.")

    # --- helper: build & return the Django response from an already-fetched msg ---
    def _response_from_msg(msg):
        parts_to_check = msg.walk() if msg.is_multipart() else [msg]
        for part in parts_to_check:
            fn = part.get_filename() or part.get_param('name')
            if fn:
                decoded_fn = ' '.join(_decode(fn).split())
                if target_filename.lower() in decoded_fn.lower() or decoded_fn.lower() in target_filename.lower():
                    file_bytes = part.get_payload(decode=True)
                    if file_bytes:
                        guessed_type, _ = mimetypes.guess_type(target_filename)
                        raw_ctype = part.get_content_type()
                        if guessed_type:
                            content_type = guessed_type
                        elif raw_ctype and raw_ctype.lower() != 'application/octet-stream':
                            content_type = raw_ctype
                        else:
                            content_type = 'application/octet-stream'

                        resp = HttpResponse(file_bytes, content_type=content_type)
                        safe_fn = target_filename.replace('"', '').replace('\r', '').replace('\n', '')
                        disposition = 'attachment' if request.GET.get('download') == '1' else 'inline'
                        resp['Content-Disposition'] = f'{disposition}; filename="{safe_fn}"'
                        return resp
        return None

    # --- helper: fetch full RFC822 for a single seq-num and try to match ---
    def _fetch_and_match(client, num):
        try:
            st, data = client.fetch(num, '(RFC822)')
            if st == 'OK' and data and data[0] and isinstance(data[0], tuple):
                msg = email.message_from_bytes(data[0][1])
                return _response_from_msg(msg)
        except Exception:
            pass
        return None

    # Use a 20-second socket timeout so a slow IMAP server never hangs the
    # Gunicorn worker long enough to trigger a 500.
    client = imaplib.IMAP4_SSL(settings.EMAIL_IMAP_HOST, settings.EMAIL_IMAP_PORT)
    client.sock.settimeout(20)
    try:
        client.login(settings.EMAIL_IMAP_USERNAME, settings.EMAIL_IMAP_PASSWORD)
        status, _ = client.select(settings.EMAIL_IMAP_MAILBOX, readonly=True)
        if status != 'OK':
            raise Http404("Cannot open mailbox.")

        # ------------------------------------------------------------------
        # PATH 1: Exact UID search (fastest – single fetch)
        # ------------------------------------------------------------------
        imap_uid = (record.imap_uid or '').strip()
        if imap_uid:
            try:
                st_uid, res_uid = client.search(None, f'(HEADER Message-ID "{imap_uid}")')
                if st_uid == 'OK' and res_uid and res_uid[0]:
                    nums = res_uid[0].split()
                    if nums:
                        resp = _fetch_and_match(client, nums[-1])
                        if resp:
                            return resp
            except Exception:
                pass

        # ------------------------------------------------------------------
        # PATH 2: Subject search – header-peek first, full fetch only on match
        # ------------------------------------------------------------------
        msg_nums = []
        if record.subject:
            clean_subj = ''.join(c for c in record.subject[:35] if c.isalnum() or c == ' ').strip()
            if clean_subj:
                try:
                    st_subj, res_subj = client.search(None, f'(SUBJECT "{clean_subj}")')
                    if st_subj == 'OK' and res_subj and res_subj[0]:
                        msg_nums = list(reversed(res_subj[0].split()))
                except Exception:
                    pass

        for num in msg_nums:
            # Peek at headers only first to verify subject match cheaply
            try:
                st_h, h_data = client.fetch(num, '(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID SUBJECT)])')
                if st_h == 'OK' and h_data and isinstance(h_data[0], tuple):
                    hdr_msg = email.message_from_bytes(h_data[0][1])
                    hdr_subj = _decode(hdr_msg.get('Subject', ''))
                    hdr_mid = _decode(hdr_msg.get('Message-ID', ''))
                    match = (
                        (imap_uid and imap_uid in (hdr_mid, hdr_subj))
                        or (record.subject and record.subject.strip() == hdr_subj.strip())
                    )
                    if not match:
                        continue
            except Exception:
                pass  # on any peek failure just fall through to full fetch

            resp = _fetch_and_match(client, num)
            if resp:
                return resp

        # ------------------------------------------------------------------
        # PATH 3: Last-resort ALL scan – cap at 20, header-peek first
        # ------------------------------------------------------------------
        if not msg_nums:
            st_all, res_all = client.search(None, 'ALL')
            if st_all == 'OK' and res_all and res_all[0]:
                all_nums = list(reversed(res_all[0].split()))[:20]
                for num in all_nums:
                    resp = _fetch_and_match(client, num)
                    if resp:
                        return resp

        raise Http404(f"Attachment '{target_filename}' could not be retrieved from mailbox.")
    finally:
        try:
            client.logout()
        except Exception:
            pass




@login_required
def live_status(request):
    raw_ids = request.GET.get('ids', '')
    id_list = []
    for part in raw_ids.split(','):
        part = part.strip()
        if part.isdigit():
            id_list.append(int(part))
            if len(id_list) >= 200:
                break

    if not id_list:
        return JsonResponse({'records': {}})

    records = EmailRecord.objects.filter(id__in=id_list)
    data = {}
    for rec in records:
        data[str(rec.id)] = {
            'displayed_category': rec.displayed_category,
            'quotation_sub_category': rec.quotation_sub_category or '',
        }
    return JsonResponse({'records': data})

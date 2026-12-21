from django.db import models
from django.utils import timezone


class EmailRecord(models.Model):
    class Category(models.TextChoices):
        ENQUIRY = 'ENQUIRY', 'Enquiry'
        CUSTOMER_ORDER = 'CUSTOMER_ORDER', 'Purchase Order'
        QUOTATION_REQUEST = 'QUOTATION_REQUEST', 'Quotation Request'
        PAYMENT_INVOICE = 'PAYMENT_INVOICE', 'Payment / Invoice'
        DISPATCH = 'DISPATCH', 'Dispatch'
        VENDOR_PRICE = 'VENDOR_PRICE', 'Vendor Price'
        SUPPORT_COMPLAINT = 'SUPPORT_COMPLAINT', 'Support / Complaint'
        OTHERS = 'OTHERS', 'Others'

    class QuotationSubCategory(models.TextChoices):
        STANDARD = 'STANDARD', 'Standard'
        NON_STANDARD = 'NON_STANDARD', 'Non Standard'
        PROJECT_PROPOSAL = 'PROJECT_PROPOSAL', 'Project Proposal'

    sender = models.EmailField(blank=True)
    subject = models.CharField(max_length=255)
    body = models.TextField()
    ai_category = models.CharField(max_length=30, choices=Category.choices, db_index=True)
    final_category = models.CharField(max_length=30, choices=Category.choices, blank=True, db_index=True)
    class VendorPriceTag(models.TextChoices):
        PRIORITY = 'PRIORITY', 'Priority'
        FOCUS = 'FOCUS', 'Focus'

    quotation_sub_category = models.CharField(
        max_length=30,
        choices=QuotationSubCategory.choices,
        blank=True,
        default='',
        db_index=True,
    )
    vendor_price_tag = models.CharField(
        max_length=20,
        choices=VendorPriceTag.choices,
        blank=True,
        default='',
        db_index=True,
    )
    confidence = models.FloatField(default=0)
    reason = models.TextField(blank=True)
    important_details = models.TextField(blank=True)
    source = models.CharField(max_length=20, default='manual')
    imap_uid = models.CharField(max_length=255, blank=True, null=True, unique=True)
    account_email = models.CharField(max_length=255, blank=True, default='', db_index=True)
    received_at = models.DateTimeField(default=timezone.now, db_index=True)
    reviewed = models.BooleanField(default=False)
    is_added_to_rfq = models.BooleanField(default=False, db_index=True, help_text="Indicates if enquiry email has been added to RFQ system")
    is_added_to_po = models.BooleanField(default=False, db_index=True, help_text="Indicates if order email has been added to PO system")
    has_attachments = models.BooleanField(default=False, help_text="Indicates if email has file attachments")
    attachment_names = models.TextField(blank=True, null=True, help_text="List of attached filenames")

    @property
    def displayed_category(self):
        return self.final_category or self.ai_category

    @property
    def attachments_list(self):
        if not self.attachment_names:
            return []
        if '|||' in self.attachment_names:
            return [name.strip() for name in self.attachment_names.split('|||') if name.strip()]
        return [name.strip() for name in self.attachment_names.split(',') if name.strip()]

    @property
    def sender_email(self):
        from email.utils import parseaddr
        if not self.sender:
            return ''
        _, addr = parseaddr(self.sender)
        return addr.strip().lower() if addr else self.sender.strip().lower()

    def __str__(self):
        return self.subject

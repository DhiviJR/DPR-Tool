from django.conf import settings
from django.db import models
from django.utils import timezone
from datetime import datetime

from customers.models import Customer
from products.models import CustomerProduct
from suppliers.models import Supplier


class RFQ(models.Model):
    rfq_no = models.CharField(max_length=100, unique=True, blank=True, null=True)
    mail_date = models.DateField()
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='rfqs')
    enquiry_details = models.TextField()
    remarks = models.TextField(blank=True, null=True)
    attachment = models.FileField(upload_to='rfq_attachments/', blank=True, null=True)
    source_email = models.ForeignKey(
        'email_classifier.EmailRecord',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='rfqs',
        help_text="Original email record from which this RFQ was created"
    )
    
    # Email Follow-up Alert System Fields
    # Tracks when the quotation email was sent to the customer
    email_sent_date = models.DateTimeField(null=True, blank=True, help_text="Date and time when quotation email was sent to customer")
    
    # Calculated deadline for customer quotation confirmation (email_sent_date + 3 days)
    quotation_due_date = models.DateField(null=True, blank=True, help_text="Deadline for customer to confirm quotation (email_sent_date + 3 days)")
    
    # Flag to track if quotation email has been sent
    quotation_email_sent = models.BooleanField(default=False, help_text="Indicates if quotation email has been sent to customer")
    
    # Flag to track if quotation has been prepared
    quotation_prepared = models.BooleanField(default=False, help_text="Indicates if quotation has been prepared/generated")
    price_request_to_purchase = models.BooleanField(default=False, help_text="Indicates if price request was sent to Purchase role")
    price_sent_by_purchase = models.BooleanField(default=False, help_text="Indicates if Purchase sent price details back to App Engineer")
    
    # Flag to track if customer has confirmed the quotation
    customer_confirmed = models.BooleanField(default=False, help_text="Indicates if customer has confirmed the quotation")

    # Sub-category for Quotation Request SLA tracking
    SUB_CAT_STANDARD = 'STANDARD'
    SUB_CAT_NON_STANDARD = 'NON_STANDARD'
    SUB_CAT_PROJECT_PROPOSAL = 'PROJECT_PROPOSAL'
    QUOTATION_SUB_CATEGORY_CHOICES = [
        (SUB_CAT_STANDARD, 'Standard'),
        (SUB_CAT_NON_STANDARD, 'Non Standard'),
        (SUB_CAT_PROJECT_PROPOSAL, 'Project Proposal'),
    ]
    QUOTATION_SUB_CATEGORY_SLA_DAYS = {
        SUB_CAT_STANDARD: 3,
        SUB_CAT_NON_STANDARD: 5,
        SUB_CAT_PROJECT_PROPOSAL: 10,
    }
    quotation_sub_category = models.CharField(
        max_length=30,
        choices=QUOTATION_SUB_CATEGORY_CHOICES,
        blank=True,
        default='',
        db_index=True,
        help_text="Sub-category for Quotation Request (Standard: 3d, Non Standard: 5d, Project Proposal: 10d)"
    )

    # Quotation approval workflow: the Application Engineer prepares the
    # quotation, the admin approves/denies it, and only an approved quotation
    # can be emailed by the Application Engineer.
    APPROVAL_NONE = 'NONE'
    APPROVAL_PENDING = 'PENDING'
    APPROVAL_APPROVED = 'APPROVED'
    APPROVAL_DENIED = 'DENIED'
    APPROVAL_CHOICES = [
        (APPROVAL_NONE, 'Not Sent For Approval'),
        (APPROVAL_PENDING, 'Pending Admin Approval'),
        (APPROVAL_APPROVED, 'Approved By Admin'),
        (APPROVAL_DENIED, 'Denied By Admin'),
    ]

    quotation_approval_status = models.CharField(
        max_length=10,
        choices=APPROVAL_CHOICES,
        default=APPROVAL_NONE,
        db_index=True,
        help_text="Admin approval state of the prepared quotation"
    )
    quotation_approval_requested_at = models.DateTimeField(null=True, blank=True)
    quotation_approval_requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='rfq_quotation_approval_requests'
    )
    quotation_approval_assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='rfq_quotation_approval_assignments'
    )
    quotation_approval_decided_at = models.DateTimeField(null=True, blank=True)
    quotation_approval_decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='rfq_quotation_approval_decisions'
    )
    sla_operation_notified_at = models.DateTimeField(null=True, blank=True)
    sla_admin_notified_at = models.DateTimeField(null=True, blank=True)
    quotation_approval_remarks = models.TextField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-mail_date', '-created_at']

    def __str__(self):
        return self.rfq_no

    def save(self, *args, **kwargs):
        if not self.rfq_no:
            year = datetime.now().year
            last_record = RFQ.objects.order_by('-id').first()
            next_id = last_record.id + 1 if last_record else 1
            self.rfq_no = f"RFQ-{year}-{next_id:04d}"
        super().save(*args, **kwargs)

    @property
    def is_quotation_approved(self):
        return self.quotation_approval_status == self.APPROVAL_APPROVED

    @property
    def is_quotation_approval_pending(self):
        return self.quotation_approval_status == self.APPROVAL_PENDING

    @property
    def all_attachments(self):
        atts = list(self.attachments.all())
        if atts:
            return atts
        if self.attachment:
            class LegacyAttachmentWrapper:
                def __init__(self, file_field):
                    self.id = 0
                    self.file = file_field
                    from pathlib import PurePath
                    self.file_name = PurePath(file_field.name).name if file_field else ''
                @property
                def url(self):
                    return self.file.url
            return [LegacyAttachmentWrapper(self.attachment)]
        return []


class RFQAttachment(models.Model):
    rfq = models.ForeignKey(RFQ, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to='rfq_attachments/')
    file_name = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']

    @property
    def url(self):
        return self.file.url if self.file else ''

    def save(self, *args, **kwargs):
        if not self.file_name and self.file:
            from pathlib import PurePath
            self.file_name = PurePath(self.file.name).name
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.rfq.rfq_no} - {self.file_name}"


class RFQProduct(models.Model):
    rfq = models.ForeignKey(RFQ, on_delete=models.CASCADE, related_name='products')
    product_name = models.CharField(max_length=255)
    product_type = models.CharField(
        max_length=50,
        choices=CustomerProduct.PRODUCT_TYPE_CHOICES,
        blank=True,
        null=True
    )
    price_known = models.BooleanField(default=True)
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        blank=True,
        null=True,
        related_name='rfq_price_requests'
    )
    suppliers = models.ManyToManyField(
        Supplier,
        blank=True,
        related_name='rfq_multi_price_requests'
    )
    quantity = models.IntegerField(default=0)
    unit = models.CharField(max_length=20, default="No's", blank=True, null=True)
    rate_per_unit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    value = models.DecimalField(max_digits=12, decimal_places=2)
    quotation_email_sent = models.BooleanField(
        default=False,
        help_text="Indicates if quotation email has been sent for this product"
    )
    quotation_prepared = models.BooleanField(
        default=False,
        help_text="Indicates if quotation has been prepared for this product"
    )
    remarks = models.TextField(blank=True, null=True)
    product_specifications = models.JSONField(blank=True, null=True, default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    def get_formatted_specifications(self):
        if not self.product_specifications or not isinstance(self.product_specifications, dict):
            return ""
        items = []
        for k, v in self.product_specifications.items():
            if v and str(v).strip():
                items.append(f"{k}: {v}")
        return " | ".join(items)

    @property
    def display_name(self):
        specs = self.get_formatted_specifications()
        if specs:
            return f"{self.product_name} ({specs})"
        return self.product_name

    def __str__(self):
        return f"{self.rfq.rfq_no} - {self.product_name}"


class RFQSupplierPrice(models.Model):
    product = models.ForeignKey(
        RFQProduct,
        on_delete=models.CASCADE,
        related_name='supplier_prices'
    )
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name='rfq_supplier_prices'
    )
    price = models.DecimalField(max_digits=12, decimal_places=2)
    value = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('product', 'supplier')
        ordering = ['supplier__supplier_name']

    def __str__(self):
        return f"{self.product} - {self.supplier}: {self.price}"


class RFQQuotation(models.Model):
    rfq = models.ForeignKey(RFQ, on_delete=models.CASCADE, related_name='quotations')
    quotation_number = models.CharField(max_length=120)
    revision_number = models.PositiveIntegerField(default=0)
    products_snapshot = models.JSONField(default=list, blank=True)
    email_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        unique_together = ('rfq', 'quotation_number')

    def __str__(self):
        return self.quotation_number


class RFQEmailMessage(models.Model):
    DIRECTION_CHOICES = (
        ('OUT', 'Outgoing'),
        ('IN', 'Incoming'),
    )

    rfq = models.ForeignKey(RFQ, on_delete=models.CASCADE, related_name='email_messages')
    message_id = models.CharField(max_length=255, unique=True)
    in_reply_to = models.CharField(max_length=255, blank=True, null=True)
    references = models.TextField(blank=True, null=True)
    sender = models.CharField(max_length=255)
    recipients = models.TextField()
    cc_recipients = models.TextField(blank=True, null=True)
    subject = models.CharField(max_length=500)
    body = models.TextField(blank=True, null=True)
    direction = models.CharField(max_length=10, choices=DIRECTION_CHOICES, default='OUT')
    sent_at = models.DateTimeField()
    has_attachments = models.BooleanField(default=False)
    attachment_names = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sent_at', 'created_at']

    def __str__(self):
        return f"{self.direction} - {self.rfq.rfq_no} - {self.subject}"






class RFQQuotationApprovalLog(models.Model):
    """Stores every quotation approval request and admin decision with user details."""

    rfq = models.ForeignKey(RFQ, on_delete=models.CASCADE, related_name='approval_logs')
    rfq_no = models.CharField(max_length=100, db_index=True)
    quotation = models.ForeignKey(
        RFQQuotation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approval_logs'
    )
    quotation_no = models.CharField(max_length=100, blank=True, default='')
    customer_name = models.CharField(max_length=255, blank=True, default='')

    status = models.CharField(
        max_length=10,
        choices=RFQ.APPROVAL_CHOICES,
        default=RFQ.APPROVAL_PENDING,
        db_index=True
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='quotation_approval_requests_sent'
    )
    requested_by_username = models.CharField(max_length=150, blank=True, default='')
    requested_at = models.DateTimeField(default=timezone.now, db_index=True)

    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='quotation_approval_requests_decided'
    )
    decided_by_username = models.CharField(max_length=150, blank=True, default='')
    decided_at = models.DateTimeField(null=True, blank=True)
    remarks = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ['-requested_at', '-id']

    def __str__(self):
        return f"{self.rfq_no} ({self.quotation_no or 'No Quote'}) - {self.status} by {self.requested_by_username}"


class MarginApprovalRequest(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('APPROVED', 'Approved'),
        ('DENIED', 'Denied'),
    ]
    rfq = models.ForeignKey(RFQ, on_delete=models.CASCADE, related_name='margin_approval_requests')
    rfq_no = models.CharField(max_length=100, blank=True, default='')
    user_detail_name = models.CharField(max_length=255, blank=True, default='')
    user_margin = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    min_allowed_profit = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    requested_profit = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    details = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='margin_approval_requests_sent'
    )
    requested_by_username = models.CharField(max_length=150, blank=True, default='')
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='margin_approval_requests_decided'
    )
    decided_by_username = models.CharField(max_length=150, blank=True, default='')
    decided_at = models.DateTimeField(null=True, blank=True)
    remarks = models.TextField(blank=True, null=True)

    class Meta:
        ordering = ['-requested_at', '-id']

    def __str__(self):
        return f"Margin {self.rfq_no} ({self.requested_profit}% < {self.min_allowed_profit}%) - {self.status}"

"""Database models for ScopeLock change requests and line items."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class ChangeRequest(models.Model):
    """A structured client change request managed through ScopeLock."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"

    class Currency(models.TextChoices):
        INR = "INR", "INR (₹)"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="change_requests",
    )
    client_name = models.CharField(max_length=150)
    project_name = models.CharField(max_length=150)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    currency = models.CharField(
        max_length=3,
        choices=Currency.choices,
        default=Currency.INR,
    )
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    additional_days = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    public_token = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        editable=False,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(total_amount__gte=Decimal("0.00")),
                name="changerequest_total_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["draft", "pending", "approved", "declined"]),
                name="changerequest_valid_status",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.reference} — {self.client_name}: {self.title}"

    @property
    def reference(self) -> str:
        """Stable, race-free display reference derived from the database primary key."""
        if self.pk is None:
            return "CR-NEW"
        return f"CR-{self.pk:03d}"

    @property
    def is_editable(self) -> bool:
        return self.status in (self.Status.DRAFT, self.Status.PENDING)

    @property
    def is_final(self) -> bool:
        return self.status in (self.Status.APPROVED, self.Status.DECLINED)

    @property
    def is_published(self) -> bool:
        return self.status in (self.Status.PENDING, self.Status.APPROVED, self.Status.DECLINED)

    def clean(self) -> None:
        super().clean()
        if self.currency != self.Currency.INR:
            raise ValidationError({"currency": "Only INR currency is supported in this MVP."})
        for field in ("client_name", "project_name", "title"):
            value = getattr(self, field, "")
            if not value or not value.strip():
                raise ValidationError({field: "This field cannot be blank."})


class ChangeRequestItem(models.Model):
    """An individual priced deliverable inside a ChangeRequest."""

    change_request = models.ForeignKey(
        ChangeRequest,
        on_delete=models.CASCADE,
        related_name="items",
    )
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True, default="")
    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gt=Decimal("0.00")),
                name="changerequestitem_price_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.price})"

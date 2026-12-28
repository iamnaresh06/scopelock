"""Shared business logic for ScopeLock.

Both Django views and MCP tools call these functions so validation, financial
calculations, status transitions, and atomic persistence live in one place.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone

from proposals.models import ChangeRequest, ChangeRequestItem

SUPPORTED_CURRENCIES = frozenset({ChangeRequest.Currency.INR.value})
MAX_ITEM_PRICE = Decimal("10000000.00")
MAX_ITEMS = 25
MAX_ADDITIONAL_DAYS = 365
MAX_CLIENT_NAME_LEN = 150
MAX_PROJECT_NAME_LEN = 150
MAX_TITLE_LEN = 200
MAX_DESCRIPTION_LEN = 5000
MAX_ITEM_NAME_LEN = 160
MAX_ITEM_DESCRIPTION_LEN = 2000
TWO_PLACES = Decimal("0.01")


class ServiceError(Exception):
    """Base error raised by business service operations."""

    def __init__(self, message: str, field_errors: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field_errors = field_errors or {}


class ValidationServiceError(ServiceError):
    """Raised when input fails domain validation."""


class InvalidTransitionError(ServiceError):
    """Raised when an operation violates change request lifecycle rules."""


class PermissionServiceError(ServiceError):
    """Raised when an actor does not own the target change request."""


def _clean_text(
    value: Any,
    *,
    field_name: str,
    label: str,
    max_length: int,
    required: bool = True,
) -> str:
    if value is None:
        if required:
            raise ValidationServiceError(f"{label} is required.", {field_name: f"{label} is required."})
        return ""
    if not isinstance(value, str):
        raise ValidationServiceError(f"{label} must be text.", {field_name: f"{label} must be text."})
    cleaned = value.strip()
    if required and not cleaned:
        raise ValidationServiceError(f"{label} cannot be blank.", {field_name: f"{label} cannot be blank."})
    if len(cleaned) > max_length:
        msg = f"{label} must be {max_length} characters or fewer."
        raise ValidationServiceError(msg, {field_name: msg})
    return cleaned


def parse_decimal_price(value: Any, *, field_name: str = "price", label: str = "Item price") -> Decimal:
    """Parse and strictly validate a positive monetary amount using Decimal arithmetic."""
    if isinstance(value, bool) or value is None:
        msg = f"{label} must be a valid positive number."
        raise ValidationServiceError(msg, {field_name: msg})

    raw = str(value).strip() if not isinstance(value, Decimal) else str(value)
    if not raw:
        msg = f"{label} is required."
        raise ValidationServiceError(msg, {field_name: msg})

    try:
        amount = Decimal(raw)
    except InvalidOperation as exc:
        msg = f"{label} '{raw}' is not a valid monetary amount."
        raise ValidationServiceError(msg, {field_name: msg}) from exc

    if not amount.is_finite():
        msg = f"{label} must be a finite number."
        raise ValidationServiceError(msg, {field_name: msg})

    if amount <= Decimal("0"):
        msg = f"{label} must be greater than zero."
        raise ValidationServiceError(msg, {field_name: msg})

    if amount > MAX_ITEM_PRICE:
        msg = f"{label} cannot exceed ₹{MAX_ITEM_PRICE:,.2f}."
        raise ValidationServiceError(msg, {field_name: msg})

    # Enforce at most 2 decimal places so silent rounding never alters an invoice line.
    if amount.as_tuple().exponent < -2:
        normalized = amount.normalize()
        if normalized.as_tuple().exponent < -2:
            msg = f"{label} can have at most 2 decimal places."
            raise ValidationServiceError(msg, {field_name: msg})

    return amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def validate_currency(currency: Any) -> str:
    """Validate and normalize currency code (INR only for MVP)."""
    cleaned = _clean_text(currency, field_name="currency", label="Currency", max_length=10, required=True).upper()
    if cleaned not in SUPPORTED_CURRENCIES:
        msg = f"Unsupported currency '{cleaned}'. Only INR is supported in this MVP."
        raise ValidationServiceError(msg, {"currency": msg})
    return cleaned


def validate_additional_days(additional_days: Any) -> int:
    """Validate additional working days (non-negative integer within sensible bounds)."""
    if isinstance(additional_days, bool) or additional_days is None:
        msg = "Additional working days must be a whole number of 0 or greater."
        raise ValidationServiceError(msg, {"additional_days": msg})
    if isinstance(additional_days, float) and not additional_days.is_integer():
        msg = "Additional working days must be a whole number."
        raise ValidationServiceError(msg, {"additional_days": msg})
    try:
        days = int(additional_days)
    except (ValueError, TypeError) as exc:
        msg = "Additional working days must be a whole number."
        raise ValidationServiceError(msg, {"additional_days": msg}) from exc

    if isinstance(additional_days, str) and additional_days.strip() != str(days):
        msg = "Additional working days must be a whole number."
        raise ValidationServiceError(msg, {"additional_days": msg})

    if days < 0:
        msg = "Additional working days cannot be negative."
        raise ValidationServiceError(msg, {"additional_days": msg})
    if days > MAX_ADDITIONAL_DAYS:
        msg = f"Additional working days cannot exceed {MAX_ADDITIONAL_DAYS}."
        raise ValidationServiceError(msg, {"additional_days": msg})
    return days


def validate_items(items: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """Validate a list of structured line items and return normalized dicts."""
    if items is None or isinstance(items, (str, bytes)) or not isinstance(items, Sequence):
        msg = "At least one line item is required."
        raise ValidationServiceError(msg, {"items": msg})

    if len(items) == 0:
        msg = "At least one line item is required."
        raise ValidationServiceError(msg, {"items": msg})

    if len(items) > MAX_ITEMS:
        msg = f"A change request cannot have more than {MAX_ITEMS} line items."
        raise ValidationServiceError(msg, {"items": msg})

    normalized: list[dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, Mapping):
            msg = f"Line item {idx} must be an object with name, description, and price."
            raise ValidationServiceError(msg, {"items": msg})

        name = _clean_text(
            item.get("name"),
            field_name=f"items.{idx}.name",
            label=f"Item {idx} name",
            max_length=MAX_ITEM_NAME_LEN,
            required=True,
        )
        description = _clean_text(
            item.get("description", ""),
            field_name=f"items.{idx}.description",
            label=f"Item {idx} description",
            max_length=MAX_ITEM_DESCRIPTION_LEN,
            required=False,
        )
        price = parse_decimal_price(
            item.get("price"),
            field_name=f"items.{idx}.price",
            label=f"Item {idx} price",
        )
        normalized.append(
            {
                "name": name,
                "description": description,
                "price": price,
                "display_order": idx,
            }
        )
    return normalized


def calculate_total(items: Iterable[Mapping[str, Any] | ChangeRequestItem]) -> Decimal:
    """Compute the authoritative total using Decimal arithmetic."""
    total = Decimal("0.00")
    for item in items:
        price = item.price if isinstance(item, ChangeRequestItem) else item["price"]
        if not isinstance(price, Decimal):
            price = parse_decimal_price(price)
        total += price
    return total.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def generate_public_token() -> str:
    """Generate a cryptographically secure URL-safe approval token."""
    return secrets.token_urlsafe(32)


def get_demo_owner():
    """Return the dedicated demo workspace user configured by DEMO_USERNAME."""
    user_model = get_user_model()
    username = settings.DEMO_USERNAME
    try:
        return user_model.objects.get(username=username)
    except user_model.DoesNotExist as exc:
        raise ServiceError(
            f"Demo workspace user '{username}' does not exist. "
            "Run 'python manage.py ensure_demo_user' before accepting MCP requests."
        ) from exc


def format_inr(amount: Decimal | int | str) -> str:
    """Format a Decimal amount with Indian digit grouping (e.g. ₹1,75,000 or ₹15,000.50)."""
    dec = Decimal(str(amount)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    negative = dec < 0
    dec = abs(dec)
    whole, frac = f"{dec:.2f}".split(".")

    if len(whole) > 3:
        last_three = whole[-3:]
        rest = whole[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        grouped = ",".join(groups) + "," + last_three
    else:
        grouped = whole

    prefix = "-₹" if negative else "₹"
    if frac == "00":
        return f"{prefix}{grouped}"
    return f"{prefix}{grouped}.{frac}"


def build_request_urls(change_request: ChangeRequest, base_url: str | None = None) -> dict[str, str]:
    """Construct absolute URLs from APP_BASE_URL (or supplied base_url)."""
    root = (base_url or settings.APP_BASE_URL).rstrip("/")
    urls = {
        "edit_url": f"{root}{reverse('edit_request', kwargs={'pk': change_request.pk})}",
        "dashboard_url": f"{root}{reverse('dashboard')}",
    }
    if change_request.public_token:
        urls["approval_url"] = f"{root}{reverse('approval', kwargs={'token': change_request.public_token})}"
    return urls


def create_change_request(
    *,
    owner,
    client_name: str,
    project_name: str,
    title: str,
    description: str = "",
    items: Sequence[Mapping[str, Any]],
    additional_days: int = 0,
    currency: str = "INR",
) -> ChangeRequest:
    """Validate and atomically create a new DRAFT change request with its items."""
    clean_client = _clean_text(client_name, field_name="client_name", label="Client name", max_length=MAX_CLIENT_NAME_LEN)
    clean_project = _clean_text(project_name, field_name="project_name", label="Project name", max_length=MAX_PROJECT_NAME_LEN)
    clean_title = _clean_text(title, field_name="title", label="Request title", max_length=MAX_TITLE_LEN)
    clean_description = _clean_text(
        description,
        field_name="description",
        label="Description",
        max_length=MAX_DESCRIPTION_LEN,
        required=False,
    )
    clean_currency = validate_currency(currency)
    clean_days = validate_additional_days(additional_days)
    clean_items = validate_items(items)
    server_total = calculate_total(clean_items)

    with transaction.atomic():
        change_request = ChangeRequest.objects.create(
            owner=owner,
            client_name=clean_client,
            project_name=clean_project,
            title=clean_title,
            description=clean_description,
            currency=clean_currency,
            total_amount=server_total,
            additional_days=clean_days,
            status=ChangeRequest.Status.DRAFT,
        )
        ChangeRequestItem.objects.bulk_create(
            [
                ChangeRequestItem(
                    change_request=change_request,
                    name=item["name"],
                    description=item["description"],
                    price=item["price"],
                    display_order=item["display_order"],
                )
                for item in clean_items
            ]
        )

    return change_request


def update_change_request(
    *,
    change_request_id: int,
    actor,
    client_name: str,
    project_name: str,
    title: str,
    description: str = "",
    items: Sequence[Mapping[str, Any]],
    additional_days: int = 0,
    currency: str = "INR",
) -> ChangeRequest:
    """Validate and atomically update a DRAFT or PENDING change request owned by actor."""
    clean_client = _clean_text(client_name, field_name="client_name", label="Client name", max_length=MAX_CLIENT_NAME_LEN)
    clean_project = _clean_text(project_name, field_name="project_name", label="Project name", max_length=MAX_PROJECT_NAME_LEN)
    clean_title = _clean_text(title, field_name="title", label="Request title", max_length=MAX_TITLE_LEN)
    clean_description = _clean_text(
        description,
        field_name="description",
        label="Description",
        max_length=MAX_DESCRIPTION_LEN,
        required=False,
    )
    clean_currency = validate_currency(currency)
    clean_days = validate_additional_days(additional_days)
    clean_items = validate_items(items)
    server_total = calculate_total(clean_items)

    with transaction.atomic():
        change_request = ChangeRequest.objects.select_for_update().get(pk=change_request_id)
        if change_request.owner_id != actor.id:
            raise PermissionServiceError("You do not have permission to edit this change request.")
        if change_request.status not in (ChangeRequest.Status.DRAFT, ChangeRequest.Status.PENDING):
            raise InvalidTransitionError("Approved or declined change requests are locked and cannot be edited.")

        change_request.client_name = clean_client
        change_request.project_name = clean_project
        change_request.title = clean_title
        change_request.description = clean_description
        change_request.currency = clean_currency
        change_request.additional_days = clean_days
        change_request.total_amount = server_total
        change_request.save(
            update_fields=[
                "client_name",
                "project_name",
                "title",
                "description",
                "currency",
                "additional_days",
                "total_amount",
                "updated_at",
            ]
        )

        change_request.items.all().delete()
        ChangeRequestItem.objects.bulk_create(
            [
                ChangeRequestItem(
                    change_request=change_request,
                    name=item["name"],
                    description=item["description"],
                    price=item["price"],
                    display_order=item["display_order"],
                )
                for item in clean_items
            ]
        )

    return change_request


def publish_change_request(*, change_request_id: int, actor) -> ChangeRequest:
    """Transition a valid DRAFT change request to PENDING and generate a secure approval token."""
    with transaction.atomic():
        change_request = ChangeRequest.objects.select_for_update().get(pk=change_request_id)
        if change_request.owner_id != actor.id:
            raise PermissionServiceError("You do not have permission to publish this change request.")
        if change_request.status != ChangeRequest.Status.DRAFT:
            raise InvalidTransitionError("Only draft change requests can be published.")

        _clean_text(change_request.client_name, field_name="client_name", label="Client name", max_length=MAX_CLIENT_NAME_LEN)
        _clean_text(change_request.project_name, field_name="project_name", label="Project name", max_length=MAX_PROJECT_NAME_LEN)
        _clean_text(change_request.title, field_name="title", label="Request title", max_length=MAX_TITLE_LEN)
        validate_currency(change_request.currency)
        validate_additional_days(change_request.additional_days)

        saved_items = list(change_request.items.all())
        if not saved_items:
            raise ValidationServiceError("Cannot publish a change request with no line items.", {"items": "Add at least one item."})
        for idx, item in enumerate(saved_items, start=1):
            parse_decimal_price(item.price, field_name=f"items.{idx}.price", label=f"Item {idx} price")

        change_request.total_amount = calculate_total(saved_items)
        change_request.status = ChangeRequest.Status.PENDING
        change_request.published_at = timezone.now()

        for _ in range(5):
            token = generate_public_token()
            change_request.public_token = token
            try:
                with transaction.atomic():
                    change_request.save(
                        update_fields=["total_amount", "status", "published_at", "public_token", "updated_at"]
                    )
                break
            except IntegrityError:
                continue
        else:
            raise ServiceError("Could not generate a unique approval token. Please try again.")

    return change_request


def _decide_change_request(*, token: str, target_status: str) -> ChangeRequest:
    """Record an immutable client approval or decline decision for a PENDING request."""
    if not token or not token.strip():
        raise ChangeRequest.DoesNotExist("Invalid approval token.")

    with transaction.atomic():
        change_request = ChangeRequest.objects.select_for_update().get(public_token=token)
        if change_request.status == ChangeRequest.Status.DRAFT:
            raise InvalidTransitionError("This change request has not been published yet.")
        if change_request.status in (ChangeRequest.Status.APPROVED, ChangeRequest.Status.DECLINED):
            raise InvalidTransitionError(
                f"This change request has already been {change_request.status} and cannot be modified."
            )
        if change_request.status != ChangeRequest.Status.PENDING:
            raise InvalidTransitionError("This change request is not awaiting a decision.")

        change_request.status = target_status
        change_request.decided_at = timezone.now()
        change_request.save(update_fields=["status", "decided_at", "updated_at"])

    return change_request


def approve_change_request(*, token: str) -> ChangeRequest:
    """Approve a pending change request via its public approval token."""
    return _decide_change_request(token=token, target_status=ChangeRequest.Status.APPROVED)


def decline_change_request(*, token: str) -> ChangeRequest:
    """Decline a pending change request via its public approval token."""
    return _decide_change_request(token=token, target_status=ChangeRequest.Status.DECLINED)


def delete_change_request(*, change_request_id: int, actor) -> str:
    """Delete a DRAFT or PENDING change request owned by actor.

    Approved and declined records are preserved as immutable client decisions.
    Returns the deleted request's display reference (e.g. 'CR-001').
    """
    with transaction.atomic():
        change_request = ChangeRequest.objects.select_for_update().get(pk=change_request_id)
        if change_request.owner_id != actor.id:
            raise PermissionServiceError("You do not have permission to delete this change request.")
        if change_request.status not in (ChangeRequest.Status.DRAFT, ChangeRequest.Status.PENDING):
            raise InvalidTransitionError(
                "Approved or declined change requests are permanently locked and cannot be deleted."
            )
        reference = change_request.reference
        change_request.delete()
    return reference


def get_dashboard_metrics(owner) -> dict[str, Any]:
    """Compute real-time business summary metrics from database records."""
    zero = Value(Decimal("0.00"))
    aggregated = ChangeRequest.objects.filter(owner=owner).aggregate(
        approved_value=Coalesce(
            Sum("total_amount", filter=Q(status=ChangeRequest.Status.APPROVED)),
            zero,
        ),
        pending_value=Coalesce(
            Sum("total_amount", filter=Q(status=ChangeRequest.Status.PENDING)),
            zero,
        ),
        draft_count=Count("id", filter=Q(status=ChangeRequest.Status.DRAFT)),
        pending_count=Count("id", filter=Q(status=ChangeRequest.Status.PENDING)),
        approved_count=Count("id", filter=Q(status=ChangeRequest.Status.APPROVED)),
        declined_count=Count("id", filter=Q(status=ChangeRequest.Status.DECLINED)),
        total_count=Count("id"),
    )
    return aggregated

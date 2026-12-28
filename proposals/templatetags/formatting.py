"""Template filters for ScopeLock INR formatting and status display."""

from decimal import Decimal, InvalidOperation

from django import template

from proposals.services import format_inr

register = template.Library()


@register.filter(name="inr")
def inr_filter(value) -> str:
    """Format a numeric or Decimal value as Indian Rupees (e.g. ₹15,000)."""
    if value is None or value == "":
        return "₹0"
    try:
        return format_inr(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError):
        return "₹0"


@register.filter(name="days_label")
def days_label(value) -> str:
    """Format additional working days with proper singular/plural wording."""
    try:
        days = int(value)
    except (ValueError, TypeError):
        return "0 days"
    if days == 0:
        return "No extra days"
    if days == 1:
        return "1 day"
    return f"{days} days"

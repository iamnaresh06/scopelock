"""Django forms and inline formsets for editing ScopeLock change requests."""

from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from proposals import services
from proposals.models import ChangeRequest, ChangeRequestItem


class ChangeRequestForm(forms.ModelForm):
    """Form for editing the header details of a DRAFT change request."""

    class Meta:
        model = ChangeRequest
        fields = [
            "client_name",
            "project_name",
            "title",
            "description",
            "additional_days",
            "currency",
        ]
        widgets = {
            "client_name": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "e.g. ABC Technologies",
                    "maxlength": services.MAX_CLIENT_NAME_LEN,
                }
            ),
            "project_name": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "e.g. Website Development",
                    "maxlength": services.MAX_PROJECT_NAME_LEN,
                }
            ),
            "title": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "e.g. Additional Website Features",
                    "maxlength": services.MAX_TITLE_LEN,
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "form-control form-textarea",
                    "rows": 3,
                    "placeholder": "Summary of the out-of-scope work requested by the client.",
                    "maxlength": services.MAX_DESCRIPTION_LEN,
                }
            ),
            "additional_days": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": 0,
                    "max": services.MAX_ADDITIONAL_DAYS,
                    "step": 1,
                    "id": "id_additional_days",
                }
            ),
            "currency": forms.Select(
                attrs={
                    "class": "form-control",
                    "id": "id_currency",
                }
            ),
        }
        labels = {
            "client_name": "Client Name",
            "project_name": "Project Name",
            "title": "Change Request Title",
            "description": "Scope Summary",
            "additional_days": "Additional Working Days",
            "currency": "Currency",
        }

    def clean_client_name(self) -> str:
        value = (self.cleaned_data.get("client_name") or "").strip()
        if not value:
            raise ValidationError("Client name is required.")
        return value

    def clean_project_name(self) -> str:
        value = (self.cleaned_data.get("project_name") or "").strip()
        if not value:
            raise ValidationError("Project name is required.")
        return value

    def clean_title(self) -> str:
        value = (self.cleaned_data.get("title") or "").strip()
        if not value:
            raise ValidationError("Change request title is required.")
        return value

    def clean_description(self) -> str:
        return (self.cleaned_data.get("description") or "").strip()

    def clean_additional_days(self) -> int:
        days = self.cleaned_data.get("additional_days")
        try:
            return services.validate_additional_days(days)
        except services.ValidationServiceError as exc:
            raise ValidationError(exc.message) from exc

    def clean_currency(self) -> str:
        currency = self.cleaned_data.get("currency")
        try:
            return services.validate_currency(currency)
        except services.ValidationServiceError as exc:
            raise ValidationError(exc.message) from exc


class ChangeRequestItemForm(forms.ModelForm):
    """Form for an individual deliverable line item."""

    class Meta:
        model = ChangeRequestItem
        fields = ["name", "description", "price"]
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "form-control item-name-input",
                    "placeholder": "e.g. Admin Dashboard",
                    "maxlength": services.MAX_ITEM_NAME_LEN,
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "form-control form-textarea item-desc-input",
                    "rows": 2,
                    "placeholder": "Describe what is included in this feature or deliverable.",
                    "maxlength": services.MAX_ITEM_DESCRIPTION_LEN,
                }
            ),
            "price": forms.NumberInput(
                attrs={
                    "class": "form-control item-price-input",
                    "placeholder": "0",
                    "min": "0.01",
                    "max": str(int(services.MAX_ITEM_PRICE)),
                    "step": "0.01",
                }
            ),
        }
        labels = {
            "name": "Feature / Deliverable",
            "description": "Description",
            "price": "Price (₹)",
        }

    def clean_name(self) -> str:
        value = (self.cleaned_data.get("name") or "").strip()
        if not value:
            raise ValidationError("Feature name is required.")
        return value

    def clean_description(self) -> str:
        return (self.cleaned_data.get("description") or "").strip()

    def clean_price(self) -> Decimal:
        price = self.cleaned_data.get("price")
        try:
            return services.parse_decimal_price(price, field_name="price", label="Price")
        except services.ValidationServiceError as exc:
            raise ValidationError(exc.message) from exc


class BaseChangeRequestItemFormSet(BaseInlineFormSet):
    """Ensure every change request has between 1 and MAX_ITEMS valid line items."""

    def clean(self) -> None:
        super().clean()
        if any(self.errors):
            return

        active_count = 0
        for form in self.forms:
            if not hasattr(form, "cleaned_data") or not form.cleaned_data:
                continue
            if self.can_delete and self._should_delete_form(form):
                continue
            active_count += 1

        if active_count == 0:
            raise ValidationError("Add at least one deliverable line item before saving.")
        if active_count > services.MAX_ITEMS:
            raise ValidationError(f"A change request cannot exceed {services.MAX_ITEMS} line items.")


ChangeRequestItemFormSet = inlineformset_factory(
    ChangeRequest,
    ChangeRequestItem,
    form=ChangeRequestItemForm,
    formset=BaseChangeRequestItemFormSet,
    extra=0,
    can_delete=True,
)

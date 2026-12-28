"""Django views for ScopeLock."""

from __future__ import annotations

import re

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db.models import Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from proposals import services
from proposals.forms import ChangeRequestForm, ChangeRequestItemFormSet
from proposals.models import ChangeRequest

SAMPLE_CLAUDE_PROMPT = (
    "Create a change request in ScopeLock for ABC Technologies. "
    "The project is Website Development. Add Google login for ₹3,000, "
    "Razorpay integration for ₹5,000 and an admin dashboard for ₹7,000. "
    "The additional work requires seven working days. "
    "Write professional descriptions for each feature."
)

VALID_STATUS_FILTERS = {
    ChangeRequest.Status.DRAFT.value,
    ChangeRequest.Status.PENDING.value,
    ChangeRequest.Status.APPROVED.value,
    ChangeRequest.Status.DECLINED.value,
}


def _get_mcp_url() -> str:
    return f"{settings.APP_BASE_URL.rstrip('/')}/mcp"


def _mark_no_store(response: HttpResponse, *, same_origin_referrer: bool = False) -> HttpResponse:
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    if same_origin_referrer:
        # Use same-origin (not no-referrer) so browsers send Origin on same-origin
        # CSRF-protected POST forms while still hiding the token from external sites.
        response["Referrer-Policy"] = "same-origin"
    return response


@require_GET
def favicon_view(request: HttpRequest) -> HttpResponse:
    """Return 204 for /favicon.ico requests (inline SVG icon is defined in base.html)."""
    return HttpResponse(status=204)


def home_view(request: HttpRequest) -> HttpResponse:
    """Redirect authenticated users to the dashboard, others to login."""
    if request.user.is_authenticated:
        return redirect("dashboard")
    return redirect("login")


@require_GET
def health_view(request: HttpRequest) -> HttpResponse:
    """Lightweight health check endpoint for Render."""
    return JsonResponse({"status": "ok"})


class CustomLoginView(LoginView):
    """Minimal B2B SaaS sign-in page using Django's built-in authentication."""

    template_name = "login.html"
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["demo_username"] = settings.DEMO_USERNAME
        return context


@login_required
def dashboard_view(request: HttpRequest) -> HttpResponse:
    """Freelancer dashboard showing metrics, request table, filters, and Claude setup."""
    status_filter = (request.GET.get("status") or "").strip().lower()
    if status_filter not in VALID_STATUS_FILTERS:
        status_filter = ""
    search_query = (request.GET.get("q") or "").strip()

    queryset = ChangeRequest.objects.filter(owner=request.user).prefetch_related("items")

    if status_filter:
        queryset = queryset.filter(status=status_filter)

    if search_query:
        query_filter = (
            Q(client_name__icontains=search_query)
            | Q(project_name__icontains=search_query)
            | Q(title__icontains=search_query)
        )
        # Support searching by reference like "CR-001" or "1".
        match = re.fullmatch(r"(?:cr-)?0*(\d+)", search_query, flags=re.IGNORECASE)
        if match:
            query_filter |= Q(pk=int(match.group(1)))
        queryset = queryset.filter(query_filter)

    requests_list = list(queryset)
    for req in requests_list:
        req.urls = services.build_request_urls(req)  # type: ignore[attr-defined]

    metrics = services.get_dashboard_metrics(request.user)
    status_tabs = [
        {"value": "", "label": "All", "count": metrics["total_count"]},
        {"value": ChangeRequest.Status.DRAFT.value, "label": "Draft", "count": metrics["draft_count"]},
        {"value": ChangeRequest.Status.PENDING.value, "label": "Pending", "count": metrics["pending_count"]},
        {"value": ChangeRequest.Status.APPROVED.value, "label": "Approved", "count": metrics["approved_count"]},
        {"value": ChangeRequest.Status.DECLINED.value, "label": "Declined", "count": metrics["declined_count"]},
    ]

    just_published_req = None
    published_pk_raw = (request.GET.get("published") or "").strip()
    if published_pk_raw.isdigit():
        candidate = (
            ChangeRequest.objects.filter(owner=request.user, pk=int(published_pk_raw))
            .exclude(status=ChangeRequest.Status.DRAFT)
            .first()
        )
        if candidate and candidate.public_token:
            candidate.urls = services.build_request_urls(candidate)  # type: ignore[attr-defined]
            just_published_req = candidate

    context = {
        "requests": requests_list,
        "metrics": metrics,
        "status_filter": status_filter,
        "search_query": search_query,
        "has_any_requests": metrics["total_count"] > 0,
        "mcp_url": _get_mcp_url(),
        "sample_prompt": SAMPLE_CLAUDE_PROMPT,
        "status_tabs": status_tabs,
        "just_published_req": just_published_req,
    }
    return _mark_no_store(render(request, "dashboard.html", context))


@login_required
def edit_request_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Edit a DRAFT change request, or inspect a locked PENDING/APPROVED/DECLINED request."""
    change_request = get_object_or_404(
        ChangeRequest.objects.prefetch_related("items"),
        pk=pk,
        owner=request.user,
    )
    is_editable = change_request.is_editable

    if request.method == "POST":
        if not is_editable:
            messages.error(
                request,
                "Approved or declined change requests are permanently locked and cannot be edited.",
            )
            return redirect("edit_request", pk=change_request.pk)

        action = (request.POST.get("action") or "save").strip().lower()
        was_pending = change_request.status == ChangeRequest.Status.PENDING
        form = ChangeRequestForm(request.POST, instance=change_request)
        formset = ChangeRequestItemFormSet(request.POST, instance=change_request, prefix="items")

        if form.is_valid() and formset.is_valid():
            items_payload = []
            for item_form in formset.forms:
                if not item_form.cleaned_data:
                    continue
                if item_form.cleaned_data.get("DELETE"):
                    continue
                items_payload.append(
                    {
                        "name": item_form.cleaned_data["name"],
                        "description": item_form.cleaned_data["description"],
                        "price": item_form.cleaned_data["price"],
                    }
                )

            try:
                updated = services.update_change_request(
                    change_request_id=change_request.pk,
                    actor=request.user,
                    client_name=form.cleaned_data["client_name"],
                    project_name=form.cleaned_data["project_name"],
                    title=form.cleaned_data["title"],
                    description=form.cleaned_data["description"],
                    items=items_payload,
                    additional_days=form.cleaned_data["additional_days"],
                    currency=form.cleaned_data["currency"],
                )

                if action == "publish" and not was_pending:
                    services.publish_change_request(
                        change_request_id=updated.pk,
                        actor=request.user,
                    )
                    messages.success(
                        request,
                        f"{updated.reference} is published! Share the approval link below with {updated.client_name}.",
                    )
                    return redirect(f"{reverse('edit_request', kwargs={'pk': updated.pk})}?published=1")

                if was_pending:
                    messages.success(
                        request,
                        f"Updated {updated.reference} to {services.format_inr(updated.total_amount)}. Your client's approval link shows the latest version immediately.",
                    )
                else:
                    messages.success(
                        request,
                        f"Saved draft {updated.reference}. Total updated to {services.format_inr(updated.total_amount)}.",
                    )
                return redirect("edit_request", pk=updated.pk)

            except services.ServiceError as exc:
                messages.error(request, exc.message)
        else:
            messages.error(request, "Please fix the highlighted errors before saving.")
    else:
        form = ChangeRequestForm(instance=change_request)
        formset = ChangeRequestItemFormSet(instance=change_request, prefix="items")

    urls = services.build_request_urls(change_request)
    items = list(change_request.items.all())

    context = {
        "change_request": change_request,
        "form": form,
        "formset": formset,
        "items": items,
        "is_editable": is_editable,
        "urls": urls,
        "just_published": request.GET.get("published") == "1",
        "max_items": services.MAX_ITEMS,
        "mcp_url": _get_mcp_url(),
        "sample_prompt": SAMPLE_CLAUDE_PROMPT,
    }
    return _mark_no_store(render(request, "edit_request.html", context))


@login_required
@require_POST
def publish_request_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Publish a saved DRAFT change request via POST (used from dashboard quick-action)."""
    change_request = get_object_or_404(ChangeRequest, pk=pk, owner=request.user)
    next_target = (request.POST.get("next") or "").strip().lower()

    try:
        published = services.publish_change_request(
            change_request_id=change_request.pk,
            actor=request.user,
        )
        messages.success(
            request,
            f"{published.reference} published! Your client approval link is ready to copy.",
        )
        if next_target == "dashboard":
            return redirect(f"{reverse('dashboard')}?published={published.pk}")
        return redirect(f"{reverse('edit_request', kwargs={'pk': published.pk})}?published=1")
    except services.ServiceError as exc:
        messages.error(request, exc.message)
        if next_target == "dashboard":
            return redirect("dashboard")
        return redirect("edit_request", pk=change_request.pk)


@login_required
@require_POST
def delete_request_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Delete a DRAFT or PENDING change request via POST."""
    change_request = get_object_or_404(ChangeRequest, pk=pk, owner=request.user)
    try:
        reference = services.delete_change_request(
            change_request_id=change_request.pk,
            actor=request.user,
        )
        messages.success(request, f"Deleted {reference}.")
        return redirect("dashboard")
    except services.ServiceError as exc:
        messages.error(request, exc.message)
        return redirect("edit_request", pk=change_request.pk)


def approval_view(request: HttpRequest, token: str) -> HttpResponse:
    """Public client proposal and approval/decline page accessed by secure token."""
    change_request = (
        ChangeRequest.objects.prefetch_related("items")
        .filter(public_token=token)
        .first()
    )

    if change_request is None or change_request.status == ChangeRequest.Status.DRAFT:
        response = render(request, "approval.html", {"invalid_link": True}, status=404)
        return _mark_no_store(response, same_origin_referrer=True)

    was_updated_after_publish = bool(
        change_request.published_at
        and change_request.updated_at
        and (change_request.updated_at - change_request.published_at).total_seconds() > 2
    )

    if request.method == "POST":
        decision = (request.POST.get("decision") or "").strip().lower()
        try:
            if decision == "approve":
                updated = services.approve_change_request(token=token)
                messages.success(
                    request,
                    f"Thank you! You approved {updated.reference} for {services.format_inr(updated.total_amount)}.",
                )
            elif decision == "decline":
                updated = services.decline_change_request(token=token)
                messages.info(
                    request,
                    f"Your decision has been recorded: {updated.reference} was declined.",
                )
            else:
                messages.error(request, "Invalid action. Please choose Approve or Decline.")
                context = {
                    "invalid_link": False,
                    "change_request": change_request,
                    "items": list(change_request.items.all()),
                    "was_updated_after_publish": was_updated_after_publish,
                }
                return _mark_no_store(
                    render(request, "approval.html", context, status=400),
                    same_origin_referrer=True,
                )
        except services.InvalidTransitionError as exc:
            messages.warning(request, exc.message)
        except ChangeRequest.DoesNotExist:
            response = render(request, "approval.html", {"invalid_link": True}, status=404)
            return _mark_no_store(response, same_origin_referrer=True)
        except services.ServiceError as exc:
            messages.error(request, exc.message)

        return redirect("approval", token=token)

    context = {
        "invalid_link": False,
        "change_request": change_request,
        "items": list(change_request.items.all()),
        "was_updated_after_publish": was_updated_after_publish,
    }
    return _mark_no_store(render(request, "approval.html", context), same_origin_referrer=True)

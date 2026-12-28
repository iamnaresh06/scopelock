"""Remote Model Context Protocol (MCP) server for ScopeLock.

Uses the official Python MCP SDK (`mcp` 2.4.1) with `MCPServer` and
Streamable HTTP transport exposed at `/mcp`.

Important design guarantees:
- Contains zero AI inference calls and zero AI provider credentials.
- Reuses `proposals.services` for all validation, pricing math, and atomic persistence.
- Creates editable DRAFT change requests only; publication requires a human action in ScopeLock.
- Does not expose anonymous read/lookup tools for private client records.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlparse

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import close_old_connections
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field

from proposals import services

logger = logging.getLogger(__name__)

# Set by ClientIPCaptureMiddleware in config/asgi.py for best-effort rate limiting.
_client_ip_var: contextvars.ContextVar[str] = contextvars.ContextVar("scopelock_client_ip", default="unknown")

_rate_lock = threading.Lock()
_request_buckets: dict[str, deque[float]] = {}
_MAX_TRACKED_KEYS = 1024


def _check_rate_limit() -> None:
    """Enforce a best-effort single-instance sliding-window rate limit per client IP."""
    max_requests = max(1, int(getattr(settings, "MCP_RATE_LIMIT_MAX_REQUESTS", 30)))
    window_seconds = max(60, int(getattr(settings, "MCP_RATE_LIMIT_WINDOW_SECONDS", 3600)))
    client_ip = _client_ip_var.get() or "unknown"
    now = time.monotonic()
    cutoff = now - window_seconds

    with _rate_lock:
        if len(_request_buckets) > _MAX_TRACKED_KEYS:
            stale_keys = [k for k, v in _request_buckets.items() if not v or v[-1] < cutoff]
            for key in stale_keys:
                _request_buckets.pop(key, None)

        bucket = _request_buckets.setdefault(client_ip, deque())
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= max_requests:
            raise ToolError(
                "Rate limit exceeded for the ScopeLock demo sandbox. "
                "Please wait a while before creating another change request."
            )
        bucket.append(now)


def reset_rate_limiter() -> None:
    """Clear in-memory rate limit state (intended for automated tests)."""
    with _rate_lock:
        _request_buckets.clear()


class ChangeRequestItemInput(BaseModel):
    """Structured deliverable item supplied by Claude for a change request."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=services.MAX_ITEM_NAME_LEN,
        description="Short, clear name of the requested extra feature or deliverable (e.g. 'Google Login').",
    )
    description: str = Field(
        default="",
        max_length=services.MAX_ITEM_DESCRIPTION_LEN,
        description="Professional description explaining what is included in this deliverable.",
    )
    price: float = Field(
        ...,
        gt=0,
        le=float(services.MAX_ITEM_PRICE),
        description=(
            "Positive price in INR as a number only (e.g. 3000 or 7500.50). "
            "Do not include currency symbols or commas. Always use prices provided by the user."
        ),
    )


mcp = MCPServer(
    name="ScopeLock",
    title="ScopeLock — Client Change Request Platform",
    description=(
        "Create structured, editable client change requests in ScopeLock. "
        "ScopeLock saves drafts, computes server-side INR totals, lets humans review and edit "
        "before publishing, and provides secure approval links for clients."
    ),
    instructions=(
        "Use `create_change_request` when the user wants to turn extra client requirements "
        "into a formal change request in ScopeLock. Extract prices and timelines directly from "
        "the user's message; ask for clarification if the client name, features, or prices are "
        "missing. Requests are always created as editable drafts in the demo sandbox workspace "
        "and cannot be auto-published — direct the user to `edit_url` to review, adjust pricing "
        "if needed, and publish a client approval link."
    ),
    version="1.0.0",
)


def _create_change_request_sync(payload: dict[str, Any]) -> dict[str, Any]:
    """Run synchronous Django ORM work safely with fresh connection hygiene."""
    close_old_connections()
    try:
        owner = services.get_demo_owner()
        change_request = services.create_change_request(
            owner=owner,
            client_name=payload["client_name"],
            project_name=payload["project_name"],
            title=payload["title"],
            description=payload["description"],
            items=payload["items"],
            additional_days=payload["additional_days"],
            currency=payload["currency"],
        )
        urls = services.build_request_urls(change_request)
        return {
            "success": True,
            "request_reference": change_request.reference,
            "client_name": change_request.client_name,
            "project_name": change_request.project_name,
            "title": change_request.title,
            "total_amount": f"{change_request.total_amount:.2f}",
            "currency": change_request.currency,
            "additional_days": change_request.additional_days,
            "status": change_request.status,
            "item_count": len(payload["items"]),
            "edit_url": urls["edit_url"],
            "dashboard_url": urls["dashboard_url"],
            "message": (
                f"Draft change request {change_request.reference} saved in ScopeLock "
                f"with server-calculated total {services.format_inr(change_request.total_amount)}. "
                "Open edit_url to review, make manual edits, and publish a client approval link."
            ),
        }
    finally:
        close_old_connections()


@mcp.tool(
    name="create_change_request",
    title="Create Change Request Draft",
    description=(
        "Create a new editable DRAFT change request in ScopeLock for out-of-scope client work. "
        "Use this after interpreting the user's request into a client name, project name, title, "
        "professional descriptions, line-item prices (INR only), and additional working days. "
        "Do NOT invent prices — ask the user if client name, features, or prices are missing. "
        "Totals are always calculated server-side. Publication requires a human action in the "
        "ScopeLock web app; this tool never publishes requests automatically."
    ),
)
async def create_change_request(
    client_name: str = Field(
        ...,
        min_length=1,
        max_length=services.MAX_CLIENT_NAME_LEN,
        description="Name of the client organization requesting extra work (e.g. 'ABC Technologies').",
    ),
    project_name: str = Field(
        ...,
        min_length=1,
        max_length=services.MAX_PROJECT_NAME_LEN,
        description="Name of the existing project (e.g. 'Website Development').",
    ),
    title: str = Field(
        ...,
        min_length=1,
        max_length=services.MAX_TITLE_LEN,
        description="Concise title summarizing the change request (e.g. 'Additional Website Features').",
    ),
    items: list[ChangeRequestItemInput] = Field(
        ...,
        min_length=1,
        max_length=services.MAX_ITEMS,
        description="One or more priced deliverables with name, description, and positive INR price.",
    ),
    additional_days: int = Field(
        ...,
        ge=0,
        le=services.MAX_ADDITIONAL_DAYS,
        description="Additional working days required beyond the original schedule (0 or greater).",
    ),
    description: str = Field(
        default="",
        max_length=services.MAX_DESCRIPTION_LEN,
        description="Overall professional summary of the out-of-scope request.",
    ),
    currency: str = Field(
        default="INR",
        description="Currency code. Only 'INR' is supported in this MVP.",
    ),
) -> dict[str, Any]:
    """Create a DRAFT change request inside the ScopeLock evaluation sandbox workspace."""
    _check_rate_limit()

    payload = {
        "client_name": client_name,
        "project_name": project_name,
        "title": title,
        "description": description,
        "items": [item.model_dump() for item in items],
        "additional_days": additional_days,
        "currency": currency,
    }

    try:
        return await sync_to_async(_create_change_request_sync, thread_sensitive=True)(payload)
    except services.ServiceError as exc:
        raise ToolError(exc.message) from exc
    except Exception as exc:
        logger.exception("Unexpected error in create_change_request MCP tool")
        raise ToolError("Unable to save the change request right now. Please try again.") from exc


def build_transport_security_settings() -> TransportSecuritySettings:
    """Build DNS-rebinding Host/Origin validation aligned with Django settings."""
    configured_hosts = list(getattr(settings, "MCP_ALLOWED_HOSTS", []))
    allowed_hosts_source = configured_hosts or list(getattr(settings, "ALLOWED_HOSTS", []))

    validate_host = True
    allowed_hosts: list[str] = []

    if "*" in allowed_hosts_source:
        validate_host = False
    else:
        for raw_host in allowed_hosts_source:
            host = raw_host.strip().lower()
            if not host:
                continue
            if host.startswith("."):
                host = host.lstrip(".")
            if host not in allowed_hosts:
                allowed_hosts.append(host)
            wildcard_port = f"{host}:*"
            if ":" not in host and wildcard_port not in allowed_hosts:
                allowed_hosts.append(wildcard_port)

        base_host = urlparse(getattr(settings, "APP_BASE_URL", "")).hostname
        if base_host:
            bh = base_host.lower()
            if bh not in allowed_hosts:
                allowed_hosts.append(bh)
            if f"{bh}:*" not in allowed_hosts:
                allowed_hosts.append(f"{bh}:*")

        if settings.DEBUG:
            for local_host in ("127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*", "[::1]:*"):
                if local_host not in allowed_hosts:
                    allowed_hosts.append(local_host)

    configured_origins = list(getattr(settings, "MCP_ALLOWED_ORIGINS", []))
    allowed_origins: list[str] = list(configured_origins) if configured_origins else []

    if not configured_origins:
        for origin in getattr(settings, "CSRF_TRUSTED_ORIGINS", []):
            if origin not in allowed_origins:
                allowed_origins.append(origin)
        for claude_origin in ("https://claude.ai", "https://www.claude.ai"):
            if claude_origin not in allowed_origins:
                allowed_origins.append(claude_origin)
        if settings.DEBUG:
            for local_origin in ("http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"):
                if local_origin not in allowed_origins:
                    allowed_origins.append(local_origin)

    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
        validate_host=validate_host,
        validate_origin=True,
    )


class ClientIPCaptureMiddleware:
    """Record client IP into a ContextVar for best-effort MCP sandbox rate limiting."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        ip = "unknown"
        if scope["type"] == "http":
            headers = dict(scope.get("headers", []))
            forwarded = headers.get(b"x-forwarded-for", b"").decode("latin-1").strip()
            if forwarded:
                ip = forwarded.split(",")[0].strip() or "unknown"
            elif scope.get("client"):
                ip = str(scope["client"][0])
        token = _client_ip_var.set(ip)
        try:
            await self.app(scope, receive, send)
        finally:
            _client_ip_var.reset(token)


def create_mcp_asgi_components():
    """Initialize the stateless Streamable HTTP MCP handler and its lifespan manager.

    Stateless HTTP + JSON response mode avoids session loss across Render Free
    cold starts and proxy restarts while remaining fully compliant with the
    MCP Streamable HTTP specification for Claude custom connectors.
    """
    transport_security = build_transport_security_settings()
    mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=transport_security,
    )
    session_manager = mcp.session_manager
    mcp_endpoint = ClientIPCaptureMiddleware(StreamableHTTPASGIApp(session_manager))

    @asynccontextmanager
    async def lifespan(_app):
        async with session_manager.run():
            yield

    return mcp_endpoint, lifespan

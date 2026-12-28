"""Automated tests for ScopeLock models, services, web views, and MCP integration."""

from __future__ import annotations

import asyncio
import json
import unittest.mock
from decimal import Decimal

import httpx2
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from starlette.applications import Starlette
from starlette.routing import Mount, Route

from proposals import mcp_server, services
from proposals.models import ChangeRequest, ChangeRequestItem

User = get_user_model()


def _sample_items():
    return [
        {
            "name": "Google Login",
            "description": "Enable authentication using Google accounts.",
            "price": 3000,
        },
        {
            "name": "Razorpay Integration",
            "description": "Integrate online payment processing.",
            "price": 5000,
        },
        {
            "name": "Admin Dashboard",
            "description": "Develop a dashboard for managing website content.",
            "price": 7000,
        },
    ]


class ModelAndServiceTests(TestCase):
    """Tests 1–10: domain models, Decimal math, validation, references, transactions."""

    def setUp(self) -> None:
        self.user = User.objects.create_user(username="freelancer", password="strong-test-password-123")

    def test_create_valid_change_request_and_items(self) -> None:
        req = services.create_change_request(
            owner=self.user,
            client_name="ABC Technologies",
            project_name="Website Development",
            title="Additional Website Features",
            description="Out-of-scope features requested after kickoff.",
            items=_sample_items(),
            additional_days=7,
            currency="INR",
        )
        self.assertEqual(req.status, ChangeRequest.Status.DRAFT)
        self.assertEqual(req.total_amount, Decimal("15000.00"))
        self.assertEqual(req.currency, "INR")
        self.assertEqual(req.additional_days, 7)
        self.assertEqual(req.items.count(), 3)
        self.assertEqual(req.reference, f"CR-{req.pk:03d}")
        self.assertIsNone(req.public_token)
        self.assertEqual(
            list(req.items.values_list("display_order", flat=True)),
            [1, 2, 3],
        )

    def test_calculate_total_uses_decimal_precision(self) -> None:
        total = services.calculate_total(
            [
                {"price": Decimal("100.10")},
                {"price": Decimal("200.20")},
                {"price": Decimal("0.30")},
            ]
        )
        self.assertEqual(total, Decimal("300.60"))

    def test_reject_negative_and_zero_prices(self) -> None:
        for bad_price in (-100, 0, "0.00", "-0.01"):
            with self.assertRaises(services.ValidationServiceError):
                services.create_change_request(
                    owner=self.user,
                    client_name="ABC",
                    project_name="Web",
                    title="Extra",
                    items=[{"name": "Feature", "description": "", "price": bad_price}],
                    additional_days=1,
                )

    def test_reject_invalid_monetary_values(self) -> None:
        for bad_price in ("abc", "NaN", "Infinity", True, None, "10.123", "99999999.00"):
            with self.assertRaises(services.ValidationServiceError):
                services.create_change_request(
                    owner=self.user,
                    client_name="ABC",
                    project_name="Web",
                    title="Extra",
                    items=[{"name": "Feature", "description": "", "price": bad_price}],
                    additional_days=1,
                )

    def test_reject_empty_items_list(self) -> None:
        with self.assertRaises(services.ValidationServiceError):
            services.create_change_request(
                owner=self.user,
                client_name="ABC",
                project_name="Web",
                title="Extra",
                items=[],
                additional_days=2,
            )

    def test_reject_invalid_additional_days_and_currency(self) -> None:
        for bad_days in (-1, 366, 1.5, "two", True, None):
            with self.assertRaises(services.ValidationServiceError):
                services.create_change_request(
                    owner=self.user,
                    client_name="ABC",
                    project_name="Web",
                    title="Extra",
                    items=[{"name": "Feature", "description": "", "price": 1000}],
                    additional_days=bad_days,
                )
        with self.assertRaises(services.ValidationServiceError):
            services.create_change_request(
                owner=self.user,
                client_name="ABC",
                project_name="Web",
                title="Extra",
                items=[{"name": "Feature", "description": "", "price": 1000}],
                additional_days=1,
                currency="USD",
            )

    def test_unique_stable_references(self) -> None:
        r1 = services.create_change_request(
            owner=self.user,
            client_name="Client A",
            project_name="Proj A",
            title="Req 1",
            items=[{"name": "A", "price": 500}],
            additional_days=1,
        )
        r2 = services.create_change_request(
            owner=self.user,
            client_name="Client B",
            project_name="Proj B",
            title="Req 2",
            items=[{"name": "B", "price": 1500}],
            additional_days=2,
        )
        self.assertNotEqual(r1.reference, r2.reference)
        r1.delete()
        r3 = services.create_change_request(
            owner=self.user,
            client_name="Client C",
            project_name="Proj C",
            title="Req 3",
            items=[{"name": "C", "price": 2500}],
            additional_days=3,
        )
        self.assertNotEqual(r2.reference, r3.reference)
        self.assertNotEqual(r1.reference, r3.reference)

    def test_transaction_rollback_on_item_save_failure(self) -> None:
        initial_count = ChangeRequest.objects.count()
        with unittest.mock.patch.object(
            ChangeRequestItem.objects,
            "bulk_create",
            side_effect=RuntimeError("Simulated DB failure"),
        ):
            with self.assertRaises(RuntimeError):
                services.create_change_request(
                    owner=self.user,
                    client_name="Rollback Co",
                    project_name="Web",
                    title="Atomic Test",
                    items=_sample_items(),
                    additional_days=5,
                )
        self.assertEqual(ChangeRequest.objects.count(), initial_count)
        self.assertEqual(ChangeRequestItem.objects.count(), 0)

    def test_format_inr_indian_grouping(self) -> None:
        self.assertEqual(services.format_inr(Decimal("15000.00")), "₹15,000")
        self.assertEqual(services.format_inr(Decimal("175000.00")), "₹1,75,000")
        self.assertEqual(services.format_inr(Decimal("2250000.50")), "₹22,50,000.50")


class DashboardAndEditorViewTests(TestCase):
    """Tests 11–20: authentication, dashboard metrics, ownership isolation, editing."""

    def setUp(self) -> None:
        self.client = Client()
        self.owner = User.objects.create_user(username="owner", password="owner-password-123")
        self.other = User.objects.create_user(username="other", password="other-password-123")
        self.req = services.create_change_request(
            owner=self.owner,
            client_name="ABC Technologies",
            project_name="Website Development",
            title="Additional Website Features",
            description="Initial scope summary.",
            items=_sample_items(),
            additional_days=7,
        )

    def test_unauthenticated_redirected_from_dashboard_and_editor(self) -> None:
        dash = self.client.get(reverse("dashboard"))
        self.assertRedirects(dash, f"{reverse('login')}?next={reverse('dashboard')}")
        edit = self.client.get(reverse("edit_request", kwargs={"pk": self.req.pk}))
        self.assertEqual(edit.status_code, 302)
        self.assertIn(reverse("login"), edit["Location"])

    def test_authenticated_dashboard_displays_record_and_metrics(self) -> None:
        approved_req = services.create_change_request(
            owner=self.owner,
            client_name="Beta Corp",
            project_name="Mobile App",
            title="Push Notifications",
            items=[{"name": "FCM Setup", "description": "Push alerts", "price": 12000}],
            additional_days=3,
        )
        approved_req = services.publish_change_request(change_request_id=approved_req.pk, actor=self.owner)
        services.approve_change_request(token=approved_req.public_token)

        pending_req = services.create_change_request(
            owner=self.owner,
            client_name="Gamma LLC",
            project_name="CRM",
            title="CSV Export",
            items=[{"name": "Exporter", "description": "Download CSV", "price": 4500}],
            additional_days=2,
        )
        services.publish_change_request(change_request_id=pending_req.pk, actor=self.owner)

        self.client.force_login(self.owner)
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "ABC Technologies")
        self.assertContains(resp, "₹15,000")
        metrics = resp.context["metrics"]
        self.assertEqual(metrics["approved_value"], Decimal("12000.00"))
        self.assertEqual(metrics["pending_value"], Decimal("4500.00"))
        self.assertEqual(metrics["draft_count"], 1)
        self.assertEqual(metrics["approved_count"], 1)

        filtered = self.client.get(reverse("dashboard"), {"status": "draft", "q": "ABC"})
        self.assertEqual(len(filtered.context["requests"]), 1)
        self.assertEqual(filtered.context["requests"][0].pk, self.req.pk)

    def test_ownership_isolation_on_dashboard_editor_and_publish(self) -> None:
        self.client.force_login(self.other)
        dash = self.client.get(reverse("dashboard"))
        self.assertEqual(len(dash.context["requests"]), 0)
        self.assertNotContains(dash, "data-table")
        self.assertNotContains(dash, "Additional Website Features")
        self.assertEqual(dash.context["metrics"]["total_count"], 0)

        edit = self.client.get(reverse("edit_request", kwargs={"pk": self.req.pk}))
        self.assertEqual(edit.status_code, 404)

        pub = self.client.post(reverse("publish_request", kwargs={"pk": self.req.pk}))
        self.assertEqual(pub.status_code, 404)

        with self.assertRaises(services.PermissionServiceError):
            services.update_change_request(
                change_request_id=self.req.pk,
                actor=self.other,
                client_name="Hacked",
                project_name="Hacked",
                title="Hacked",
                items=[{"name": "X", "price": 1}],
                additional_days=0,
            )

    def test_edit_draft_change_price_add_and_remove_items_recalculates_server_side(self) -> None:
        self.client.force_login(self.owner)
        items = list(self.req.items.all())

        # Change Admin Dashboard from 7000 -> 8000, remove Google Login, add SEO Setup for 2500.
        # Expected total: 5000 + 8000 + 2500 = 15500.
        post_data = {
            "action": "save",
            "client_name": "ABC Technologies",
            "project_name": "Website Development",
            "title": "Additional Website Features",
            "description": "Updated scope.",
            "additional_days": "8",
            "currency": "INR",
            "items-TOTAL_FORMS": "4",
            "items-INITIAL_FORMS": "3",
            "items-MIN_NUM_FORMS": "0",
            "items-MAX_NUM_FORMS": "1000",
            "items-0-id": str(items[0].pk),
            "items-0-name": items[0].name,
            "items-0-description": items[0].description,
            "items-0-price": "3000.00",
            "items-0-DELETE": "on",
            "items-1-id": str(items[1].pk),
            "items-1-name": items[1].name,
            "items-1-description": items[1].description,
            "items-1-price": "5000.00",
            "items-2-id": str(items[2].pk),
            "items-2-name": items[2].name,
            "items-2-description": items[2].description,
            "items-2-price": "8000.00",
            "items-3-id": "",
            "items-3-name": "SEO Setup",
            "items-3-description": "Meta tags and sitemap.",
            "items-3-price": "2500.00",
            "total_amount": "1.00",  # Manipulated total must be ignored server-side!
        }
        resp = self.client.post(reverse("edit_request", kwargs={"pk": self.req.pk}), post_data)
        self.assertRedirects(resp, reverse("edit_request", kwargs={"pk": self.req.pk}))

        self.req.refresh_from_db()
        self.assertEqual(self.req.total_amount, Decimal("15500.00"))
        self.assertEqual(self.req.additional_days, 8)
        self.assertEqual(self.req.items.count(), 3)
        self.assertEqual(
            list(self.req.items.values_list("name", flat=True)),
            ["Razorpay Integration", "Admin Dashboard", "SEO Setup"],
        )

    def test_edit_and_publish_saves_unsaved_edits_and_locks_record(self) -> None:
        self.client.force_login(self.owner)
        items = list(self.req.items.all())

        # Core acceptance scenario: Admin Dashboard 7000 -> 8000 => 16000, publish in one flow.
        post_data = {
            "action": "publish",
            "client_name": "ABC Technologies",
            "project_name": "Website Development",
            "title": "Additional Website Features",
            "description": "Updated summary.",
            "additional_days": "7",
            "currency": "INR",
            "items-TOTAL_FORMS": "3",
            "items-INITIAL_FORMS": "3",
            "items-MIN_NUM_FORMS": "0",
            "items-MAX_NUM_FORMS": "1000",
            "items-0-id": str(items[0].pk),
            "items-0-name": items[0].name,
            "items-0-description": items[0].description,
            "items-0-price": "3000.00",
            "items-1-id": str(items[1].pk),
            "items-1-name": items[1].name,
            "items-1-description": items[1].description,
            "items-1-price": "5000.00",
            "items-2-id": str(items[2].pk),
            "items-2-name": items[2].name,
            "items-2-description": items[2].description,
            "items-2-price": "8000.00",
        }
        resp = self.client.post(reverse("edit_request", kwargs={"pk": self.req.pk}), post_data)
        self.assertRedirects(resp, f"{reverse('edit_request', kwargs={'pk': self.req.pk})}?published=1")

        self.req.refresh_from_db()
        self.assertEqual(self.req.status, ChangeRequest.Status.PENDING)
        self.assertEqual(self.req.total_amount, Decimal("16000.00"))
        self.assertIsNotNone(self.req.public_token)
        self.assertIsNotNone(self.req.published_at)

        # Re-editing a PENDING request before client decision is allowed and preserves the token.
        new_items = list(self.req.items.all())
        pending_update = dict(post_data)
        pending_update["action"] = "save"
        pending_update["items-0-id"] = str(new_items[0].pk)
        pending_update["items-1-id"] = str(new_items[1].pk)
        pending_update["items-2-id"] = str(new_items[2].pk)
        pending_update["items-2-price"] = "9000.00"
        orig_token = self.req.public_token
        reedit_resp = self.client.post(reverse("edit_request", kwargs={"pk": self.req.pk}), pending_update)
        self.assertRedirects(reedit_resp, reverse("edit_request", kwargs={"pk": self.req.pk}))

        self.req.refresh_from_db()
        self.assertEqual(self.req.status, ChangeRequest.Status.PENDING)
        self.assertEqual(self.req.public_token, orig_token)
        self.assertEqual(self.req.total_amount, Decimal("17000.00"))

        # Once APPROVED by client, further editing is permanently blocked.
        services.approve_change_request(token=orig_token)
        blocked = self.client.post(reverse("edit_request", kwargs={"pk": self.req.pk}), pending_update)
        self.assertRedirects(blocked, reverse("edit_request", kwargs={"pk": self.req.pk}))
        with self.assertRaises(services.InvalidTransitionError):
            services.update_change_request(
                change_request_id=self.req.pk,
                actor=self.owner,
                client_name="Changed",
                project_name="Changed",
                title="Changed",
                items=[{"name": "X", "price": 100}],
                additional_days=1,
            )


class PublicApprovalTests(TestCase):
    """Tests 21–30: publishing tokens, anonymous client approval/decline, immutability."""

    def setUp(self) -> None:
        self.client = Client()
        self.owner = User.objects.create_user(username="owner", password="owner-password-123")
        self.req = services.create_change_request(
            owner=self.owner,
            client_name="ABC Technologies",
            project_name="Website Development",
            title="Additional Website Features",
            items=[
                {"name": "Google Login", "description": "OAuth", "price": 3000},
                {"name": "Razorpay Integration", "description": "Payments", "price": 5000},
                {"name": "Admin Dashboard", "description": "CMS", "price": 8000},
            ],
            additional_days=7,
        )

    def test_reject_invalid_and_unpublished_tokens(self) -> None:
        resp = self.client.get(reverse("approval", kwargs={"token": "nonexistent-token-xyz"}))
        self.assertEqual(resp.status_code, 404)
        self.assertNotContains(resp, "ABC Technologies", status_code=404)

        # Manually attach token to a DRAFT and ensure approval is still blocked.
        self.req.public_token = "draft-secret-token"
        self.req.save(update_fields=["public_token"])
        draft_resp = self.client.get(reverse("approval", kwargs={"token": "draft-secret-token"}))
        self.assertEqual(draft_resp.status_code, 404)
        with self.assertRaises(services.InvalidTransitionError):
            services.approve_change_request(token="draft-secret-token")

    def test_publish_and_approve_flow_without_login(self) -> None:
        published = services.publish_change_request(change_request_id=self.req.pk, actor=self.owner)
        token = published.public_token
        self.assertTrue(len(token) >= 32)

        url = reverse("approval", kwargs={"token": token})
        get_resp = self.client.get(url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, "Approve ₹16,000")
        self.assertEqual(get_resp["Referrer-Policy"], "same-origin")

        # Verify CSRF-enforced POST succeeds with a valid same-origin HTTPS Origin header.
        with override_settings(CSRF_TRUSTED_ORIGINS=["https://scopelock-oljd.onrender.com"], ALLOWED_HOSTS=["testserver", "scopelock-oljd.onrender.com"]):
            csrf_client = Client(enforce_csrf_checks=True)
            page = csrf_client.get(url, HTTP_HOST="scopelock-oljd.onrender.com", secure=True)
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page["Referrer-Policy"], "same-origin")
            csrf_token = page.cookies["csrftoken"].value
            approve_resp = csrf_client.post(
                url,
                {"decision": "approve", "csrfmiddlewaretoken": csrf_token},
                HTTP_HOST="scopelock-oljd.onrender.com",
                HTTP_ORIGIN="https://scopelock-oljd.onrender.com",
                secure=True,
            )
            self.assertRedirects(
                approve_resp,
                url,
                fetch_redirect_response=False,
            )

        published.refresh_from_db()
        self.assertEqual(published.status, ChangeRequest.Status.APPROVED)
        self.assertEqual(published.total_amount, Decimal("16000.00"))
        self.assertIsNotNone(published.decided_at)

        # Refresh preserves decision and removes action controls.
        after_resp = self.client.get(url)
        self.assertContains(after_resp, "Change Request Approved")
        self.assertNotContains(after_resp, 'data-open-decision="approve"')
        self.assertNotContains(after_resp, 'data-open-decision="decline"')

        # Duplicate approve and conflicting decline are both blocked.
        with self.assertRaises(services.InvalidTransitionError):
            services.approve_change_request(token=token)
        with self.assertRaises(services.InvalidTransitionError):
            services.decline_change_request(token=token)

        self.client.post(url, {"decision": "decline"})
        published.refresh_from_db()
        self.assertEqual(published.status, ChangeRequest.Status.APPROVED)
        self.assertEqual(published.total_amount, Decimal("16000.00"))

    def test_decline_flow_and_prevent_conflicting_approval(self) -> None:
        published = services.publish_change_request(change_request_id=self.req.pk, actor=self.owner)
        url = reverse("approval", kwargs={"token": published.public_token})

        resp = self.client.post(url, {"decision": "decline"})
        self.assertRedirects(resp, url)

        published.refresh_from_db()
        self.assertEqual(published.status, ChangeRequest.Status.DECLINED)
        self.assertIsNotNone(published.decided_at)

        with self.assertRaises(services.InvalidTransitionError):
            services.approve_change_request(token=published.public_token)

    def test_dashboard_reflects_client_approval(self) -> None:
        published = services.publish_change_request(change_request_id=self.req.pk, actor=self.owner)
        services.approve_change_request(token=published.public_token)

        self.client.force_login(self.owner)
        dash = self.client.get(reverse("dashboard"))
        self.assertContains(dash, "Approved")
        self.assertEqual(dash.context["metrics"]["approved_value"], Decimal("16000.00"))
        self.assertEqual(dash.context["metrics"]["approved_count"], 1)


@override_settings(
    ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"],
    APP_BASE_URL="http://127.0.0.1:8000",
    DEMO_USERNAME="demo",
)
class MCPProtocolIntegrationTests(TransactionTestCase):
    """Tests 31–40: genuine MCP Streamable HTTP initialize, tools/list, tools/call."""

    def setUp(self) -> None:
        mcp_server.reset_rate_limiter()
        self.demo_user = User.objects.create_user(username="demo", password="demo-password-for-tests")

    def _build_test_asgi_app(self) -> Starlette:
        mcp_endpoint, mcp_lifespan = mcp_server.create_mcp_asgi_components()
        app = Starlette(
            routes=[
                Route("/mcp", endpoint=mcp_endpoint),
                Route("/mcp/", endpoint=mcp_endpoint),
            ],
            lifespan=mcp_lifespan,
        )
        app.router.redirect_slashes = False
        return app

    def test_mcp_streamable_http_initialize_discover_and_create(self) -> None:
        app = self._build_test_asgi_app()

        async def run_protocol_flow():
            async with app.router.lifespan_context(app):
                transport = httpx2.ASGITransport(app=app)
                async with httpx2.AsyncClient(
                    transport=transport,
                    base_url="http://127.0.0.1:8000",
                ) as http_client:
                    async with streamable_http_client(
                        "http://127.0.0.1:8000/mcp",
                        http_client=http_client,
                    ) as (read_stream, write_stream):
                        async with ClientSession(read_stream, write_stream) as session:
                            init_result = await session.initialize()
                            self.assertEqual(init_result.server_info.name, "ScopeLock")

                            tools_result = await session.list_tools()
                            tool_names = [tool.name for tool in tools_result.tools]
                            self.assertIn("create_change_request", tool_names)

                            call_result = await session.call_tool(
                                "create_change_request",
                                {
                                    "client_name": "ABC Technologies",
                                    "project_name": "Website Development",
                                    "title": "Additional Website Features",
                                    "description": "Additional functionality outside the original scope.",
                                    "items": _sample_items(),
                                    "additional_days": 7,
                                    "currency": "INR",
                                },
                            )
                            self.assertFalse(call_result.is_error)
                            payload = json.loads(call_result.content[0].text)
                            self.assertEqual(call_result.structured_content["total_amount"], "15000.00")

                            # Invalid input must be rejected gracefully with is_error=True.
                            bad_result = await session.call_tool(
                                "create_change_request",
                                {
                                    "client_name": "Bad Client",
                                    "project_name": "Web",
                                    "title": "Invalid Price",
                                    "items": [{"name": "Broken", "description": "", "price": -500}],
                                    "additional_days": 2,
                                    "currency": "INR",
                                },
                            )
                            self.assertTrue(bad_result.is_error)

                            return payload

        payload = asyncio.run(run_protocol_flow())

        self.assertTrue(payload["success"])
        self.assertEqual(payload["client_name"], "ABC Technologies")
        self.assertEqual(payload["total_amount"], "15000.00")
        self.assertEqual(payload["currency"], "INR")
        self.assertEqual(payload["additional_days"], 7)
        self.assertEqual(payload["status"], "draft")
        self.assertTrue(payload["edit_url"].startswith("http://127.0.0.1:8000/requests/"))
        self.assertEqual(payload["dashboard_url"], "http://127.0.0.1:8000/dashboard/")

        # Verify persisted in the same Django database and visible in the dashboard.
        self.assertEqual(ChangeRequest.objects.count(), 1)
        record = ChangeRequest.objects.first()
        self.assertEqual(record.owner, self.demo_user)
        self.assertEqual(record.reference, payload["request_reference"])
        self.assertEqual(record.items.count(), 3)

        web_client = Client()
        web_client.force_login(self.demo_user)
        dash = web_client.get(reverse("dashboard"))
        self.assertContains(dash, record.reference)
        self.assertContains(dash, "ABC Technologies")
        self.assertContains(dash, "₹15,000")

    def test_mcp_transport_security_rejects_disallowed_host(self) -> None:
        with override_settings(DEBUG=False, ALLOWED_HOSTS=["scopelock.onrender.com"], APP_BASE_URL="https://scopelock.onrender.com"):
            sec = mcp_server.build_transport_security_settings()
            self.assertTrue(sec.enable_dns_rebinding_protection)
            self.assertTrue(sec.validate_host)
            self.assertIn("scopelock.onrender.com", sec.allowed_hosts)
            self.assertIn("https://claude.ai", sec.allowed_origins)

    def test_mcp_endpoint_returns_405_for_get_without_redirect(self) -> None:
        app = self._build_test_asgi_app()

        async def check_get():
            async with app.router.lifespan_context(app):
                transport = httpx2.ASGITransport(app=app)
                async with httpx2.AsyncClient(
                    transport=transport,
                    base_url="http://127.0.0.1:8000",
                    follow_redirects=False,
                ) as http_client:
                    r1 = await http_client.get("/mcp")
                    r2 = await http_client.get("/mcp/")
                    return r1.status_code, r2.status_code

        s1, s2 = asyncio.run(check_get())
        self.assertEqual(s1, 405)
        self.assertEqual(s2, 405)

    def test_mcp_rejects_disallowed_host_header(self) -> None:
        app = self._build_test_asgi_app()

        async def check_bad_host():
            async with app.router.lifespan_context(app):
                transport = httpx2.ASGITransport(app=app)
                async with httpx2.AsyncClient(
                    transport=transport,
                    base_url="http://evil.example",
                ) as http_client:
                    resp = await http_client.post(
                        "/mcp",
                        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                    )
                    return resp.status_code

        status = asyncio.run(check_bad_host())
        self.assertEqual(status, 421)

    def test_health_endpoint_and_setup_demo_user_command(self) -> None:
        from django.core.management import call_command

        resp = Client().get(reverse("health"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok"})

        call_command("setup_demo_user", username="eval_demo", password="eval-strong-password-123")
        created = User.objects.get(username="eval_demo")
        self.assertTrue(created.check_password("eval-strong-password-123"))
        self.assertFalse(created.is_superuser)


class DemoAuthenticationAndCommandTests(TestCase):
    """Comprehensive tests for `ensure_demo_user`, password hashing, and login sessions."""

    def _run_ensure(self, env_overrides: dict[str, str]):
        from io import StringIO
        from django.core.management import call_command

        out = StringIO()
        with unittest.mock.patch.dict("os.environ", env_overrides, clear=False):
            call_command("ensure_demo_user", stdout=out)
        return out.getvalue()

    def test_creates_demo_account_hashed_idempotent_and_never_logs_password(self) -> None:
        from django.contrib.auth import authenticate

        secret = "SuperSecretDemoPass!987"
        output_1 = self._run_ensure({"DEMO_USERNAME": "demo_eval", "DEMO_PASSWORD": secret})
        self.assertIn("Demo account created successfully.", output_1)
        self.assertIn("Demo account authentication verified successfully.", output_1)
        self.assertNotIn(secret, output_1)

        user = User.objects.get(username="demo_eval")
        self.assertNotEqual(user.password, secret)
        self.assertTrue(user.password.startswith("pbkdf2_"))
        self.assertTrue(user.check_password(secret))
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(authenticate(username="demo_eval", password=secret).pk, user.pk)

        # Re-running is idempotent and does not duplicate users.
        output_2 = self._run_ensure({"DEMO_USERNAME": "demo_eval", "DEMO_PASSWORD": secret})
        self.assertIn("Demo account already exists.", output_2)
        self.assertEqual(User.objects.filter(username="demo_eval").count(), 1)
        self.assertNotIn(secret, output_2)

    def test_syncs_changed_password_repairs_plaintext_and_preserves_records(self) -> None:
        self._run_ensure({"DEMO_USERNAME": "demo_eval", "DEMO_PASSWORD": "InitialPassword!1"})
        user = User.objects.get(username="demo_eval")
        req = services.create_change_request(
            owner=user,
            client_name="KeepMe Corp",
            project_name="Portal",
            title="Preserve Test",
            items=[{"name": "Feature", "description": "Kept", "price": 5000}],
            additional_days=2,
        )

        # Simulate stale/corrupted plaintext password and inactive flag.
        user.password = "plaintext-not-hashed"
        user.is_active = False
        user.save(update_fields=["password", "is_active"])

        new_secret = "UpdatedPassword!2"
        output = self._run_ensure({"DEMO_USERNAME": "demo_eval", "DEMO_PASSWORD": new_secret})
        self.assertIn("Demo account updated successfully.", output)
        self.assertNotIn(new_secret, output)

        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password(new_secret))
        self.assertEqual(ChangeRequest.objects.get(pk=req.pk).owner_id, user.pk)

    def test_protects_privileged_and_unrelated_accounts(self) -> None:
        from django.core.management.base import CommandError

        User.objects.create_superuser(username="admin_demo", email="a@example.com", password="AdminPassword!1")
        with self.assertRaises(CommandError):
            self._run_ensure({"DEMO_USERNAME": "admin_demo", "DEMO_PASSWORD": "NewPassword!2"})
        admin = User.objects.get(username="admin_demo")
        self.assertTrue(admin.check_password("AdminPassword!1"))

        User.objects.create_user(
            username="real_person",
            email="real@example.com",
            first_name="Real",
            last_name="Customer",
            password="CustomerPassword!1",
        )
        with self.assertRaises(CommandError):
            self._run_ensure({"DEMO_USERNAME": "real_person", "DEMO_PASSWORD": "NewPassword!2"})
        real = User.objects.get(username="real_person")
        self.assertTrue(real.check_password("CustomerPassword!1"))

    def test_missing_env_vars_raise_command_error(self) -> None:
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            self._run_ensure({"DEMO_USERNAME": "", "DEMO_PASSWORD": "ValidPassword!1"})
        with self.assertRaises(CommandError):
            self._run_ensure({"DEMO_USERNAME": "demo_eval", "DEMO_PASSWORD": ""})
        with self.assertRaises(CommandError):
            self._run_ensure({"DEMO_USERNAME": "demo_eval", "DEMO_PASSWORD": "   "})

    def test_login_flow_session_persistence_and_invalid_credentials(self) -> None:
        secret = "LoginFlowSecret!42"
        self._run_ensure({"DEMO_USERNAME": "demo_login", "DEMO_PASSWORD": secret})
        client = Client()

        # Invalid login stays on login page with error.
        bad = client.post(reverse("login"), {"username": "demo_login", "password": "wrong"})
        self.assertEqual(bad.status_code, 200)
        self.assertContains(bad, "Invalid username or password")

        # Valid login redirects to dashboard and session persists.
        ok = client.post(reverse("login"), {"username": "demo_login", "password": secret})
        self.assertRedirects(ok, reverse("dashboard"))
        dash = client.get(reverse("dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "demo_login")

        # Demo owner used by MCP matches the authenticated account.
        with override_settings(DEMO_USERNAME="demo_login"):
            self.assertEqual(services.get_demo_owner().username, "demo_login")

    def test_login_page_has_password_visibility_toggle(self) -> None:
        resp = Client().get(reverse("login"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'data-toggle-password="id_password"')

    def test_delete_draft_and_pending_allowed_but_finalized_blocked(self) -> None:
        owner = User.objects.create_user(username="del_owner", password="owner-password-123")
        other = User.objects.create_user(username="del_other", password="other-password-123")

        draft = services.create_change_request(
            owner=owner,
            client_name="Delete Draft Co",
            project_name="Site",
            title="Unwanted Draft",
            items=[{"name": "Extra", "description": "", "price": 2000}],
            additional_days=1,
        )
        pending = services.create_change_request(
            owner=owner,
            client_name="Delete Pending Co",
            project_name="Site",
            title="Unwanted Pending",
            items=[{"name": "Extra", "description": "", "price": 3000}],
            additional_days=2,
        )
        pending = services.publish_change_request(change_request_id=pending.pk, actor=owner)
        pending_token = pending.public_token

        approved = services.create_change_request(
            owner=owner,
            client_name="Keep Approved Co",
            project_name="Site",
            title="Locked Approved",
            items=[{"name": "Extra", "description": "", "price": 4000}],
            additional_days=3,
        )
        approved = services.publish_change_request(change_request_id=approved.pk, actor=owner)
        services.approve_change_request(token=approved.public_token)

        declined = services.create_change_request(
            owner=owner,
            client_name="Keep Declined Co",
            project_name="Site",
            title="Locked Declined",
            items=[{"name": "Extra", "description": "", "price": 1000}],
            additional_days=1,
        )
        declined = services.publish_change_request(change_request_id=declined.pk, actor=owner)
        services.decline_change_request(token=declined.public_token)

        # Other user cannot delete.
        c_other = Client()
        c_other.force_login(other)
        self.assertEqual(c_other.post(reverse("delete_request", kwargs={"pk": draft.pk})).status_code, 404)

        c_owner = Client()
        c_owner.force_login(owner)

        # Draft deletes cleanly along with its items.
        r_del_draft = c_owner.post(reverse("delete_request", kwargs={"pk": draft.pk}))
        self.assertRedirects(r_del_draft, reverse("dashboard"))
        self.assertFalse(ChangeRequest.objects.filter(pk=draft.pk).exists())
        self.assertEqual(ChangeRequestItem.objects.filter(change_request_id=draft.pk).count(), 0)

        # Pending deletes cleanly and invalidates its approval URL.
        r_del_pending = c_owner.post(reverse("delete_request", kwargs={"pk": pending.pk}))
        self.assertRedirects(r_del_pending, reverse("dashboard"))
        self.assertFalse(ChangeRequest.objects.filter(pk=pending.pk).exists())
        self.assertEqual(Client().get(reverse("approval", kwargs={"token": pending_token})).status_code, 404)

        # Approved and declined cannot be deleted via view or service.
        c_owner.post(reverse("delete_request", kwargs={"pk": approved.pk}))
        c_owner.post(reverse("delete_request", kwargs={"pk": declined.pk}))
        self.assertTrue(ChangeRequest.objects.filter(pk=approved.pk).exists())
        self.assertTrue(ChangeRequest.objects.filter(pk=declined.pk).exists())
        with self.assertRaises(services.InvalidTransitionError):
            services.delete_change_request(change_request_id=approved.pk, actor=owner)
        with self.assertRaises(services.InvalidTransitionError):
            services.delete_change_request(change_request_id=declined.pk, actor=owner)


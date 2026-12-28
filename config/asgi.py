"""ASGI entry point combining Django and the ScopeLock MCP Streamable HTTP server.

Routing:
- `/mcp` and `/mcp/` -> Official Python MCP SDK Streamable HTTP endpoint (no redirects)
- Everything else     -> Django ASGI application (web pages, static files via WhiteNoise, admin)

Run locally:
    uvicorn config.asgi:application --reload

Run in production:
    uvicorn config.asgi:application --host 0.0.0.0 --port $PORT
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Initialize Django BEFORE importing models, services, or MCP tools.
django_asgi_app = get_asgi_application()

from starlette.applications import Starlette  # noqa: E402
from starlette.routing import Mount, Route  # noqa: E402

from proposals.mcp_server import create_mcp_asgi_components  # noqa: E402

mcp_endpoint, mcp_lifespan = create_mcp_asgi_components()

application = Starlette(
    routes=[
        Route("/mcp", endpoint=mcp_endpoint),
        Route("/mcp/", endpoint=mcp_endpoint),
        Mount("/", app=django_asgi_app),
    ],
    lifespan=mcp_lifespan,
)
application.router.redirect_slashes = False

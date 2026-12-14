"""FastAPI application. Its generated OpenAPI document is the API contract."""

import logging
from importlib.metadata import version

from fastapi import Depends, FastAPI

from app.config import PublicApiDocsSettings
from app.errors import register_error_handlers
from app.openapi import install_openapi
from app.routers import (
    account,
    auth,
    complaints,
    dashboard,
    google_play,
    health,
    installment_payments,
    installment_requests,
    invitations,
    jobs,
    links,
    managers,
    me,
    notifications,
    properties,
    reauthentication,
    rent_bills,
    rooms,
    sessions,
    subscriptions,
    tenants,
    user_accounts,
)
from app.security import bearer_scheme

app_logger = logging.getLogger("app")
app_logger.setLevel(logging.INFO)
_handler = logging.StreamHandler()
_handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
app_logger.handlers = [_handler]  # replaced, not appended, so reloads keep one

app = FastAPI(
    title="Niscala API",
    version=version("niscala-api"),
    # FastAPI uses this URL for the public schema and both documentation UIs.
    openapi_url=(
        "/openapi.json" if PublicApiDocsSettings().public_api_docs_enabled else None
    ),
    generate_unique_id_function=lambda route: route.name,
)
register_error_handlers(app)
# Routers whose operations all need a session. The auth and invitations routers
# declare the requirement per operation because some of their operations are public.
session = [Depends(bearer_scheme)]
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(invitations.router)
app.include_router(jobs.router)
app.include_router(google_play.router)
app.include_router(links.router)
app.include_router(account.router, dependencies=session)
app.include_router(sessions.router, dependencies=session)
app.include_router(reauthentication.router, dependencies=session)
app.include_router(properties.router, dependencies=session)
app.include_router(properties.address_router, dependencies=session)
app.include_router(rooms.router, dependencies=session)
app.include_router(tenants.router, dependencies=session)
app.include_router(managers.router, dependencies=session)
app.include_router(complaints.router, dependencies=session)
app.include_router(complaints.categories_router, dependencies=session)
app.include_router(rent_bills.router, dependencies=session)
app.include_router(installment_payments.router, dependencies=session)
app.include_router(installment_requests.router, dependencies=session)
app.include_router(me.router, dependencies=session)
app.include_router(dashboard.router, dependencies=session)
app.include_router(notifications.router, dependencies=session)
app.include_router(notifications.me_router, dependencies=session)
app.include_router(user_accounts.router, dependencies=session)
app.include_router(subscriptions.router, dependencies=session)
app.include_router(subscriptions.plans_router, dependencies=session)
install_openapi(app)

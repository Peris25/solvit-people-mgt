from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, Request, Depends
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
import os
import logging
from pathlib import Path
from database import init_db, close_db
from automation.engine import automation_engine
from automation.seed_data import seed_all
from utils.security import SecurityHeadersMiddleware, BodySizeLimitMiddleware, BrowserOriginMiddleware

# Routes
from routes.auth_routes import router as auth_router
from routes.mfa_routes import router as mfa_router
from routes.employees import router as employees_router
from routes.solvers import router as solvers_router
from routes.solver_assessments import router as solver_assessments_router
from routes.recruitment import router as recruitment_router
from routes.onboarding import router as onboarding_router
from routes.lifecycle import router as lifecycle_router
from routes.performance import router as performance_router
from routes.surveys import router as surveys_router
from routes.retention import router as retention_router
from routes.lnd import router as lnd_router
from routes.projects import router as projects_router
from routes.compensation import router as compensation_router
from routes.recognition import router as recognition_router
from routes.budget import router as budget_router
from routes.policies import router as policies_router
from routes.disciplinary import router as disciplinary_router
from routes.benefits import router as benefits_router
from routes.calendar import router as calendar_router
from routes.leave import router as leave_router
from routes.compliance import router as compliance_router
from routes.settings import router as settings_router
from routes.ai_agent import router as ai_agent_router
from routes.forms import router as forms_router
from routes.automation_routes import router as automation_router
from routes.access import router as access_router
from routes.masters_settings import router as masters_settings_router
from routes.exports import router as exports_router
from routes.reporting import router as reporting_router
from routes.documents import router as documents_router
from routes.data_import import router as data_import_router
from routes.email_templates import router as email_templates_router
from routes.email_delivery import router as email_delivery_router
from routes.onboarding_tour import router as onboarding_tour_router
from routes.dashboard import router as dashboard_router
from routes.reminders import router as reminders_router
from routes.solver_intake import router as solver_intake_router
from reminders.engine import reminder_engine
from utils.auth import require_password_change_completed

# Exempt actual registered handlers, never a URL/header supplied by a client.
# These minimal auth routes only authenticate, recover credentials or end sessions.
_AUTH_RECOVERY_ROUTES = {("/auth/login", "POST"), ("/auth/logout", "POST"),
                         ("/auth/refresh", "POST"), ("/auth/me", "GET"),
                         ("/auth/password/change", "POST"), ("/auth/password/forgot", "POST"),
                         ("/auth/password/reset", "POST")}
SESSION_EXEMPT_ENDPOINTS = {route.endpoint for route in auth_router.routes
                            if any((route.path, method) in _AUTH_RECOVERY_ROUTES for method in route.methods)}
SESSION_EXEMPT_ENDPOINTS.update(route.endpoint for route in solver_assessments_router.routes
    if route.path in {"/solver-assessments/public/questionnaire", "/solver-assessments/public/challenge", "/solver-assessments/public/submissions"})
SESSION_EXEMPT_ENDPOINTS.update(route.endpoint for route in mfa_router.routes
    if route.path in {"/auth/mfa/status", "/auth/mfa/enroll", "/auth/mfa/confirm", "/auth/mfa/verify"})
# Preserve the existing anonymous recruitment application surface.
SESSION_EXEMPT_ENDPOINTS.update(route.endpoint for route in solver_intake_router.routes
                                if route.path in ("/solver-intake/counties", "/solver-intake/public/{rid}",
                                                  "/solver-intake/public/{rid}/challenge", "/solver-intake/public/{rid}/apply"))


async def protect_application_session(request: Request):
    # Health remains independent of DB configuration. All business/auth handlers
    # (including MFA-exempt login/refresh) receive fresh request-local permissions.
    if request.scope.get("endpoint") is health:
        yield
        return
    from database import get_db
    from utils.access_matrix import request_permissions
    from contextlib import nullcontext
    from utils.employee_integrity import employee_read_snapshot
    # Read memoization is request-local; writes always read current identities.
    with employee_read_snapshot() if request.method in {"GET", "HEAD"} else nullcontext():
        async with request_permissions(get_db()):
            if request.scope.get("endpoint") not in SESSION_EXEMPT_ENDPOINTS:
                await require_password_change_completed(request)
            yield

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Solvit People Management Platform",
    version="1.0.0",
    docs_url=None,            # disable interactive docs on production
    redoc_url=None,
    openapi_url=None,
    dependencies=[Depends(protect_application_session)],
)

# ─── CORS — restrict to the configured frontend origin (was wildcard) ───
_cors_origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
if not _cors_origins or _cors_origins == ["*"]:
    _frontend = os.environ.get("FRONTEND_URL", "").strip()
    _cors_origins = [_frontend] if _frontend else ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin for origin in _cors_origins if origin != "*"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
    expose_headers=["Content-Disposition", "Retry-After"],
    max_age=600,
)

# ─── Security headers + body-size guard ───
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(BodySizeLimitMiddleware)
app.add_middleware(BrowserOriginMiddleware)


# ─── Generic error handler — never leak stack traces / internal detail ───
@app.exception_handler(Exception)
async def _generic_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500,
                         content={"detail": "Internal server error."})

API_PREFIX = "/api"

app.include_router(auth_router, prefix=API_PREFIX)
app.include_router(mfa_router, prefix=API_PREFIX)
app.include_router(employees_router, prefix=API_PREFIX)
app.include_router(solvers_router, prefix=API_PREFIX)
app.include_router(solver_assessments_router, prefix=API_PREFIX)
app.include_router(recruitment_router, prefix=API_PREFIX)
app.include_router(onboarding_router, prefix=API_PREFIX)
app.include_router(lifecycle_router, prefix=API_PREFIX)
app.include_router(performance_router, prefix=API_PREFIX)
app.include_router(surveys_router, prefix=API_PREFIX)
app.include_router(retention_router, prefix=API_PREFIX)
app.include_router(lnd_router, prefix=API_PREFIX)
app.include_router(projects_router, prefix=API_PREFIX)
app.include_router(compensation_router, prefix=API_PREFIX)
app.include_router(recognition_router, prefix=API_PREFIX)
app.include_router(budget_router, prefix=API_PREFIX)
app.include_router(policies_router, prefix=API_PREFIX)
app.include_router(disciplinary_router, prefix=API_PREFIX)
app.include_router(benefits_router, prefix=API_PREFIX)
app.include_router(calendar_router, prefix=API_PREFIX)
app.include_router(leave_router, prefix=API_PREFIX)
app.include_router(compliance_router, prefix=API_PREFIX)
app.include_router(settings_router, prefix=API_PREFIX)
app.include_router(ai_agent_router, prefix=API_PREFIX)
app.include_router(forms_router, prefix=API_PREFIX)
app.include_router(automation_router, prefix=API_PREFIX)
app.include_router(access_router, prefix=API_PREFIX)
app.include_router(masters_settings_router, prefix=API_PREFIX)
app.include_router(exports_router, prefix=API_PREFIX)
app.include_router(reporting_router, prefix=API_PREFIX)
app.include_router(documents_router, prefix=API_PREFIX)
app.include_router(data_import_router, prefix=API_PREFIX)
app.include_router(email_templates_router, prefix=API_PREFIX)
app.include_router(email_delivery_router, prefix=API_PREFIX)
app.include_router(onboarding_tour_router, prefix=API_PREFIX)
app.include_router(dashboard_router, prefix=API_PREFIX)
app.include_router(reminders_router, prefix=API_PREFIX)
app.include_router(solver_intake_router, prefix=API_PREFIX)


@app.get("/api/health")
async def health():
    return {"status": "healthy", "app": "Solvit People Platform",
            "release": os.environ.get("RENDER_GIT_COMMIT"),
            "data_updates": {"approved_finance_weights": getattr(app.state, "finance_weight_correction", "pending"),
                             "employee_kpi_scope": getattr(app.state, "kpi_scope_correction", {"status": "pending"}),
                             "approved_growth_kpis": getattr(app.state, "growth_kpi_correction", {"status": "pending"}),
                             "approved_hr_kpis": getattr(app.state, "hr_kpi_correction", {"status": "pending"}),
                             "hr_draft_recovery": getattr(app.state, "hr_draft_recovery", {}).get("status", "pending")}}


SESSION_EXEMPT_ENDPOINTS.add(health)


@app.on_event("startup")
async def startup():
    logger.info("Starting Solvit People Platform...")
    db = await init_db()
    # Create indexes
    await db.users.create_index("email", unique=True)
    await db.employees.create_index([("tenant_id", 1), ("work_email", 1)])
    await db.solvers.create_index([("tenant_id", 1), ("phone_number", 1)])
    await db.notifications.create_index([("tenant_id", 1), ("recipient_role", 1), ("is_read", 1)])
    await db.notifications.create_index([("email_delivery_checked", 1), ("created_at", 1)])
    await db.tasks.create_index([("tenant_id", 1), ("status", 1)])
    # Security collections
    await db.audit_logs.create_index([("tenant_id", 1), ("timestamp", -1)])
    await db.audit_logs.create_index([("event", 1), ("timestamp", -1)])
    await db.revoked_refresh_tokens.create_index("jti", unique=True)
    await db.revoked_refresh_tokens.create_index("revoked_at", expireAfterSeconds=60 * 60 * 24 * 30)
    await db.user_session_invalidations.create_index("user_id", unique=True)

    if os.environ.get("APP_ENV") == "development" and os.environ.get("SEED_DEMO", "false").lower() == "true":
        await seed_all(db)
    else:
        logger.info("SEED_DEMO is not set — skipping demo data seed")
    
    # Hydrate runtime access overrides + custom roles from MongoDB
    from utils.access_matrix import load_runtime_state
    await load_runtime_state(db)
    # Explicit one-time HR-approved correction for Grace, protected by identity,
    # review-state and transaction checks. Never creates reviews or notifications.
    from utils.approved_kpi_correction import run as correct_approved_finance_weights
    app.state.finance_weight_correction = await correct_approved_finance_weights(db)
    from utils.approved_kpi_scope_correction import run as correct_employee_kpi_scopes
    app.state.kpi_scope_correction = await correct_employee_kpi_scopes(db)
    from utils.approved_growth_kpi_correction import run as correct_approved_growth_kpis
    app.state.growth_kpi_correction = await correct_approved_growth_kpis(db)
    from utils.approved_hr_kpi_correction import run as correct_approved_hr_kpis
    app.state.hr_kpi_correction = await correct_approved_hr_kpis(db)
    from utils.hr_draft_recovery import run as recover_hr_draft
    app.state.hr_draft_recovery = await recover_hr_draft(db)
    # Start automation engine
    await automation_engine.start(db)
    # Start reminder engine (registers cron jobs for all enabled rules)
    await reminder_engine.start(db)
    logger.info("✅ Solvit People Platform started successfully")


@app.on_event("shutdown")
async def shutdown():
    await close_db()
    if automation_engine.scheduler:
        automation_engine.scheduler.shutdown()
    await reminder_engine.shutdown()
    logger.info("Solvit People Platform shut down")

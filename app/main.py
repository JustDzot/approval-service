from fastapi import FastAPI

from app.logging_config import configure_logging
from app.routers import approvals, health

configure_logging()

app = FastAPI(
    title="approval-service",
    description="Approves, rejects or cancels content submitted for review before publication.",
    version="1.0.0",
)

app.include_router(health.router)
app.include_router(approvals.router)


from fastapi import FastAPI, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.api.auth import router as auth_router
from app.api.users import router as users_router
from app.api.projects import router as projects_router
from app.db.dependencies import get_db
from app.api.tasks import router as tasks_router
from app.api.approval_requests import router as approval_requests_router
from app.api.leave_requests import router as leave_requests_router
from app.api.notifications import router as notifications_router
from app.api.organizations import router as organizations_router
from app.api.approval_workflows import router as approval_workflows_router
app = FastAPI(
    title="AKMORI",
    description="Intelligent Work & Approval Management System",
    version="0.1.0",
)
app.include_router(users_router)
app.include_router(projects_router)
app.include_router(auth_router)
app.include_router(approval_requests_router)
app.include_router(tasks_router)
app.include_router(organizations_router)
app.include_router(approval_workflows_router)
app.include_router(leave_requests_router)
app.include_router(notifications_router)
@app.get("/")
def home():
    return {
        "message": "Welcome to AKMORI",
        "status": "running",
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
    }
@app.get("/health/database")
def database_health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))

    return {
        "status": "healthy",
        "database": "connected",
    }

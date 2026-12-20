from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.db.base import Base
from app.db.database import engine, SessionLocal
from app.db.seed import seed_demo_data
from app.routers import (
    health,
    auth,
    products,
    documents,
    passport,
    maintenance,
    repairs,
    claims,
    advisor,
    alerts,
    reports,
    admin,
)

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Path(settings.LOCAL_UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    # Create tables if running in local dev without external migration runner; Alembic migrations remain primary for prod
    if settings.APP_ENV == "development":
        Base.metadata.create_all(bind=engine)
    if settings.SEED_DEMO_DATA:
        db = SessionLocal()
        try:
            seed_demo_data(db)
        finally:
            db.close()
    yield


app = FastAPI(
    title="Prodexa API",
    description="AI-Powered Product Lifecycle & Warranty Intelligence Platform",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An unexpected server error occurred. Please try again."},
    )


app.include_router(health.router)

prefix = settings.API_V1_PREFIX
app.include_router(auth.router, prefix=prefix)
app.include_router(products.router, prefix=prefix)
app.include_router(documents.router, prefix=prefix)
app.include_router(passport.router, prefix=prefix)
app.include_router(maintenance.router, prefix=prefix)
app.include_router(repairs.router, prefix=prefix)
app.include_router(claims.router, prefix=prefix)
app.include_router(advisor.router, prefix=prefix)
app.include_router(alerts.router, prefix=prefix)
app.include_router(reports.router, prefix=prefix)
app.include_router(admin.router, prefix=prefix)

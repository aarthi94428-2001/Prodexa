from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.db.database import get_db

router = APIRouter(tags=["Health"])


@router.get("/health")
@router.get("/api/v1/health")
def health_check(db: Session = Depends(get_db)):
    settings = get_settings()
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database": "connected" if db_ok else "unreachable",
        "integrations": {
            "gemini_configured": settings.gemini_configured,
            "cloudinary_configured": settings.cloudinary_configured,
            "recall_configured": settings.recall_configured,
            "easyocr_enabled": settings.ENABLE_EASYOCR,
        },
    }

from fastapi import APIRouter, Depends

from app import __version__
from app.config import Settings, get_settings

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    """Liveness plus the upload limits the frontend shows (no secrets here)."""
    return {
        "ok": True,
        "version": __version__,
        "limits": {
            "max_upload_mb": settings.max_upload_mb,
            "max_pages": settings.max_pages,
            "uploads": not settings.public_mode or settings.public_uploads,
            "live_questions": settings.public_live_questions_per_ip if settings.public_mode else None,
        },
    }

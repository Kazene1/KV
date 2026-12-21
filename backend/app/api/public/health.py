"""Backend health check used by the installer and Caddy."""

from fastapi import APIRouter

from ... import __version__

router = APIRouter(tags=["public-health"])


@router.get("/api/health")
def health() -> dict:
    return {"ok": True, "version": __version__}

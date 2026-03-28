from __future__ import annotations

from app.core.gsc_client import GSCApiError


def build_failure_summary(exc: Exception, *, step: str) -> dict[str, object]:
    if isinstance(exc, GSCApiError):
        payload = exc.to_dict()
        payload["step"] = step
        return payload
    return {
        "error_type": exc.__class__.__name__,
        "message": str(exc),
        "step": step,
    }

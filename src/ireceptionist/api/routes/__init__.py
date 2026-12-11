"""Modular FastAPI APIRouter packages decomposed from app.py."""

from ireceptionist.api.routes.booking_routes import router as booking_router
from ireceptionist.api.routes.crm_routes import router as crm_router
from ireceptionist.api.routes.integrations_routes import router as integrations_router
from ireceptionist.api.routes.telephony_routes import router as telephony_router

__all__ = ["booking_router", "crm_router", "integrations_router", "telephony_router"]

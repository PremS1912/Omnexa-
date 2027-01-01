"""Mail configuration status route.

Authenticated. Reports which mail transport would actually be used
(Resend / SMTP / none) and the names of missing env vars — never any
secret values. Coordinator wiring: include this router with
``prefix="/mail"`` (exposes ``GET /api/v1/mail/status``).
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from omnexa.core.config import Settings, get_settings
from omnexa.core.mailer import mail_status
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User

router = APIRouter(tags=["Mail"])


class MailStatusResponse(BaseModel):
    configured: bool
    provider: str | None = None
    missing_env: list[str] = []


@router.get("/status", response_model=MailStatusResponse)
async def get_mail_status(
    user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MailStatusResponse:
    status = mail_status(settings)
    return MailStatusResponse(
        configured=bool(status["configured"]),
        provider=status["provider"],
        missing_env=list(status["missing_env"]),
    )

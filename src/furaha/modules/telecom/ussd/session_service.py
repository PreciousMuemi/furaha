import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from furaha.models import SessionStatus, UssdSession


DEFAULT_TTL_MINUTES = 20


class UssdSessionService:
    @staticmethod
    def expiry_time(now: datetime | None = None) -> datetime:
        ttl_minutes = int(os.getenv("USSD_SESSION_TTL_MINUTES", DEFAULT_TTL_MINUTES))
        current = now or datetime.now(timezone.utc)
        return current + timedelta(minutes=max(1, ttl_minutes))

    @staticmethod
    def get_for_update(db: Session, session_id: str) -> UssdSession | None:
        return db.scalar(
            select(UssdSession)
            .where(UssdSession.session_id == session_id)
            .with_for_update()
        )

    @staticmethod
    def is_expired(session: UssdSession, now: datetime | None = None) -> bool:
        current = now or datetime.now(timezone.utc)
        expires_at = session.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return expires_at <= current

    @staticmethod
    def new(
        session_id: str, phone_number: str, service_code: str
    ) -> UssdSession:
        return UssdSession(
            session_id=session_id,
            phone_number=phone_number,
            service_code=service_code,
            current_menu="start",
            current_step="start",
            answers={},
            status=SessionStatus.ACTIVE,
            expires_at=UssdSessionService.expiry_time(),
        )

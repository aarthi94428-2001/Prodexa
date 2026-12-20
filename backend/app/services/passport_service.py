from datetime import datetime, timezone
from typing import Optional, Any
from sqlalchemy.orm import Session
from app.models.passport_event import PassportEvent


def add_passport_event(
    db: Session,
    *,
    product_id: int,
    actor_user_id: Optional[int],
    event_type: str,
    title: str,
    description: Optional[str] = None,
    event_date: Optional[datetime] = None,
    is_verified: bool = False,
    verification_source: Optional[str] = None,
    contains_sensitive_data: bool = False,
    metadata_json: Optional[Any] = None,
) -> PassportEvent:
    event = PassportEvent(
        product_id=product_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        title=title,
        description=description,
        event_date=event_date or datetime.now(timezone.utc),
        is_verified=is_verified,
        verification_source=verification_source if is_verified else None,
        contains_sensitive_data=contains_sensitive_data,
        metadata_json=metadata_json,
    )
    db.add(event)
    return event


def mask_serial(serial: Optional[str]) -> Optional[str]:
    if not serial:
        return None
    s = serial.strip()
    if len(s) <= 4:
        return "****"
    return f"{'*' * (len(s) - 4)}{s[-4:]}"

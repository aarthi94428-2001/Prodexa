from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.orm import Session

from app.models.claim_status_history import ClaimStatusHistory
from app.models.user import User
from app.models.warranty_claim import WarrantyClaim
from app.services.audit_service import log_audit
from app.services.passport_service import add_passport_event


def record_claim_creation(
    db: Session,
    *,
    claim: WarrantyClaim,
    actor_user: User,
    notes: Optional[str] = None,
) -> ClaimStatusHistory:
    entry = ClaimStatusHistory(
        claim_id=claim.id,
        previous_status=None,
        new_status=claim.status,
        changed_by_user_id=actor_user.id,
        changed_by_email=actor_user.email,
        notes=notes or f"Claim created with initial status {claim.status}.",
    )
    db.add(entry)
    return entry


def apply_claim_status_change(
    db: Session,
    *,
    claim: WarrantyClaim,
    new_status: str,
    actor_user: User,
    notes: Optional[str] = None,
    audit_action: str = "CLAIM_STATUS_UPDATED",
    ip_address: Optional[str] = None,
    write_audit_log: bool = True,
) -> bool:
    """
    Transitions a WarrantyClaim to `new_status` if changed, recording:
    - ClaimStatusHistory entry
    - Unverified PassportEvent
    - AuditLog entry (unless caller writes its own specialized moderation audit log)
    Returns True if status changed, False if status remained identical.
    """
    previous_status = claim.status
    if new_status == previous_status:
        return False

    now = datetime.now(timezone.utc)
    claim.status = new_status
    if new_status == "Submitted" and not claim.submitted_at:
        claim.submitted_at = now
    if new_status == "Resolved":
        claim.resolved_at = now
    elif previous_status == "Resolved":
        claim.resolved_at = None

    db.add(
        ClaimStatusHistory(
            claim_id=claim.id,
            previous_status=previous_status,
            new_status=new_status,
            changed_by_user_id=actor_user.id,
            changed_by_email=actor_user.email,
            notes=notes,
        )
    )

    add_passport_event(
        db,
        product_id=claim.product_id,
        actor_user_id=actor_user.id,
        event_type="claim",
        title=f"Warranty Claim {claim.claim_number}: {previous_status} → {new_status}",
        description=notes or claim.issue_summary,
        is_verified=False,
    )

    if write_audit_log:
        log_audit(
            db,
            action=audit_action,
            resource_type="warranty_claim",
            resource_id=str(claim.id),
            actor_user_id=actor_user.id,
            actor_email=actor_user.email,
            details=(
                f"Claim {claim.claim_number} status updated from {previous_status} "
                f"to {new_status}."
            ),
            metadata_json={
                "claim_number": claim.claim_number,
                "product_id": claim.product_id,
                "old_status": previous_status,
                "new_status": new_status,
                "actor_email": actor_user.email,
                "timestamp": now.isoformat(),
                "notes": notes,
            },
            ip_address=ip_address,
        )

    return True

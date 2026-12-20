from collections import defaultdict
from datetime import date, datetime, timezone
from typing import List, Optional, Tuple
from sqlalchemy.orm import Session, joinedload

from app.models.alert import Alert
from app.models.audit_log import AuditLog
from app.models.product import Product
from app.services.audit_service import log_audit

DEFAULT_REMIND_DAYS = 30
ACTIVE_MONITOR_SOURCE = "Prodexa Warranty Monitor"
RESOLVED_SOURCE = "Prodexa Warranty Monitor (Resolved)"
DEDUP_SOURCE = "Prodexa Warranty Monitor (Deduplicated)"


def resolve_user_remind_days_with_source(db: Session, user_id: int) -> Tuple[int, bool]:
    """
    Resolve the user's persisted warranty reminder window (1-365 days), returning
    `(remind_days_before, is_default)` where `is_default=True` only if never configured.
    """
    latest_pref = (
        db.query(AuditLog)
        .filter(
            AuditLog.actor_user_id == user_id,
            AuditLog.action == "WARRANTY_ALERT_WINDOW_SET",
        )
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .first()
    )
    if latest_pref and isinstance(latest_pref.metadata_json, dict):
        val = latest_pref.metadata_json.get("remind_days_before")
        if isinstance(val, int) and 1 <= val <= 365:
            return val, False

    latest_alert = (
        db.query(Alert)
        .filter(
            Alert.user_id == user_id,
            Alert.alert_type == "warranty_expiry",
            Alert.remind_days_before.isnot(None),
        )
        .order_by(Alert.created_at.desc(), Alert.id.desc())
        .first()
    )
    if latest_alert and latest_alert.remind_days_before is not None:
        if 1 <= latest_alert.remind_days_before <= 365:
            return latest_alert.remind_days_before, latest_alert.remind_days_before == DEFAULT_REMIND_DAYS

    return DEFAULT_REMIND_DAYS, True


def resolve_user_remind_days(db: Session, user_id: int) -> int:
    """
    Resolve the user's persisted warranty reminder window (1-365 days), defaulting to 30 days.
    """
    days, _ = resolve_user_remind_days_with_source(db, user_id)
    return days


def _should_reactivate_dismissed(
    dismissed: Alert,
    *,
    end_date: date,
    severity: str,
    title: str,
) -> bool:
    """
    Preserve user dismissals unless warranty dates materially changed, the alert was previously
    auto-resolved (e.g. window narrowed/extended), or the warning escalated to urgent/expired.
    """
    if dismissed.source_name == RESOLVED_SOURCE:
        return True

    if dismissed.trigger_date is not None and dismissed.trigger_date.date() != end_date:
        return True

    if dismissed.severity != "urgent" and severity == "urgent":
        return True

    if (
        dismissed.title
        and not dismissed.title.startswith("Warranty Expired:")
        and title.startswith("Warranty Expired:")
    ):
        return True

    return False


def _resolve_active_alerts(active_alerts: List[Alert], *, reason: str) -> None:
    suffix = f"[Resolved: {reason}]"
    for alert in active_alerts:
        alert.is_dismissed = True
        alert.is_read = True
        alert.source_name = RESOLVED_SOURCE
        if suffix not in (alert.message or ""):
            alert.message = f"{alert.message} {suffix}".strip()


def sync_warranty_expiry_alerts_for_user(
    db: Session,
    user_id: int,
    default_remind_days: Optional[int] = None,
    *,
    persist_window: bool = False,
) -> int:
    """
    Idempotently synchronizes warranty expiry alerts for a user:
    - Uses explicit `default_remind_days` or the user's persisted window (default 30 days).
    - Resolves stale active alerts when warranties are extended, cleared, or products archived.
    - Preserves user dismissals unless warranty details materially change or severity escalates.
    - Resets `is_read` when a read warning alert escalates to urgent or expired.
    - Never deletes historical alert records.
    """
    if default_remind_days is not None:
        effective_remind_days = default_remind_days
        if persist_window:
            log_audit(
                db,
                action="WARRANTY_ALERT_WINDOW_SET",
                resource_type="alerts",
                actor_user_id=user_id,
                details=f"Configured warranty reminder window to {effective_remind_days} day(s).",
                metadata_json={"remind_days_before": effective_remind_days},
            )
    else:
        effective_remind_days = resolve_user_remind_days(db, user_id)

    products = (
        db.query(Product)
        .options(joinedload(Product.warranty))
        .filter(Product.user_id == user_id)
        .all()
    )
    all_expiry_alerts = (
        db.query(Alert)
        .filter(
            Alert.user_id == user_id,
            Alert.alert_type == "warranty_expiry",
        )
        .order_by(Alert.created_at.desc(), Alert.id.desc())
        .all()
    )

    alerts_by_product = defaultdict(list)
    orphaned_active: List[Alert] = []
    product_ids = {p.id for p in products}
    for alert in all_expiry_alerts:
        if alert.product_id in product_ids:
            alerts_by_product[alert.product_id].append(alert)
        elif not alert.is_dismissed:
            orphaned_active.append(alert)

    if orphaned_active:
        _resolve_active_alerts(orphaned_active, reason="Associated product no longer exists")

    today = date.today()
    created_count = 0

    for product in products:
        prod_alerts = alerts_by_product.get(product.id, [])
        active_alerts = [a for a in prod_alerts if not a.is_dismissed]
        dismissed_history = [
            a for a in prod_alerts if a.is_dismissed and a.source_name != DEDUP_SOURCE
        ]

        if product.is_archived:
            if active_alerts:
                _resolve_active_alerts(active_alerts, reason="Product archived")
            continue

        warranty = product.warranty
        if not warranty or not warranty.end_date:
            if active_alerts:
                _resolve_active_alerts(active_alerts, reason="No warranty end date recorded")
            continue

        days_left = (warranty.end_date - today).days
        if days_left > effective_remind_days:
            if active_alerts:
                _resolve_active_alerts(
                    active_alerts,
                    reason=(
                        f"Warranty end date ({warranty.end_date.isoformat()}) is outside "
                        f"the {effective_remind_days}-day reminder window"
                    ),
                )
            continue

        if days_left < 0:
            severity = "urgent"
            title = f"Warranty Expired: {product.brand} {product.name}"
            message = (
                f"Recorded {warranty.warranty_type} warranty expired on "
                f"{warranty.end_date.isoformat()} ({abs(days_left)} day(s) ago)."
            )
        else:
            severity = "warning" if days_left > 7 else "urgent"
            title = f"Warranty Expiring Soon: {product.brand} {product.name}"
            message = (
                f"Recorded {warranty.warranty_type} warranty expires on "
                f"{warranty.end_date.isoformat()} ({days_left} day(s) remaining)."
            )

        trigger_dt = datetime.combine(
            warranty.end_date,
            datetime.min.time(),
            tzinfo=timezone.utc,
        )

        if active_alerts:
            primary = active_alerts[0]
            for extra in active_alerts[1:]:
                extra.is_dismissed = True
                extra.is_read = True
                extra.source_name = DEDUP_SOURCE

            escalated_to_urgent = primary.severity != "urgent" and severity == "urgent"
            escalated_to_expired = (
                not (primary.title or "").startswith("Warranty Expired:")
                and title.startswith("Warranty Expired:")
            )
            if escalated_to_urgent or escalated_to_expired:
                primary.is_read = False

            primary.severity = severity
            primary.title = title
            primary.message = message
            primary.trigger_date = trigger_dt
            primary.remind_days_before = effective_remind_days
            if not primary.source_name:
                primary.source_name = ACTIVE_MONITOR_SOURCE
        else:
            latest_dismissed = dismissed_history[0] if dismissed_history else None
            if latest_dismissed is not None and not _should_reactivate_dismissed(
                latest_dismissed,
                end_date=warranty.end_date,
                severity=severity,
                title=title,
            ):
                latest_dismissed.remind_days_before = effective_remind_days
                continue

            db.add(
                Alert(
                    user_id=user_id,
                    product_id=product.id,
                    alert_type="warranty_expiry",
                    severity=severity,
                    title=title,
                    message=message,
                    trigger_date=trigger_dt,
                    remind_days_before=effective_remind_days,
                    source_name=ACTIVE_MONITOR_SOURCE,
                )
            )
            created_count += 1

    try:
        db.flush()
        db.commit()
    except Exception:
        db.rollback()
        raise

    return created_count

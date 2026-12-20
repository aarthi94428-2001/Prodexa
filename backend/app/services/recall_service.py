import logging
from typing import Any, Dict, List, Optional, Tuple
import httpx

from app.core.config import get_settings
from app.core.recall_security import validate_recall_url
from app.models.product import Product
from app.schemas.alert import RecallCheckResponse

logger = logging.getLogger("prodexa.recalls")


def _extract_items(data: Any) -> Tuple[bool, List[Any]]:
    if isinstance(data, list):
        return True, data
    if isinstance(data, dict) and isinstance(data.get("results"), list):
        return True, data["results"]
    return False, []


def _parse_recall_item(
    item: Any,
    *,
    product: Product,
    source_label: str,
    allowed_domains: Tuple[str, ...],
) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """
    Validate a single upstream recall item.
    Returns `(is_valid_structure, parsed_alert_or_none)`:
    - Non-dict or missing/invalid recall_id/title fields fail schema validation (`is_valid_structure=False`).
    - Unapproved or non-HTTPS notice URLs are rejected (`parsed_alert=None`, warning logged).
    """
    if not isinstance(item, dict):
        return False, None

    raw_id = item.get("recall_id") if "recall_id" in item else item.get("RecallNumber")
    raw_title = item.get("title") if "title" in item else item.get("Title")
    raw_url = item.get("url") if "url" in item else item.get("URL")

    if not isinstance(raw_id, str) or not raw_id.strip():
        return False, None
    if not isinstance(raw_title, str) or not raw_title.strip():
        return False, None

    validated_url: Optional[str] = None
    if raw_url is not None:
        if not isinstance(raw_url, str):
            return False, None
        if raw_url.strip():
            url_ok, clean_url, url_reason = validate_recall_url(
                raw_url,
                allowed_domains=allowed_domains,
                resolve_dns=False,
            )
            if not url_ok:
                logger.warning(
                    "Rejected unapproved recall notice URL for product_id=%s (%s)",
                    product.id,
                    url_reason,
                )
                return True, None
            validated_url = clean_url

    return True, {
        "product_id": product.id,
        "product_name": f"{product.brand} {product.name}",
        "recall_id": raw_id.strip(),
        "title": raw_title.strip(),
        "url": validated_url,
        "source": source_label,
    }


def check_official_recalls(products: List[Product]) -> RecallCheckResponse:
    """
    Checks official recall feeds ONLY when RECALL_API_URL is validly configured (HTTPS, SSRF-safe,
    approved official domain). Never fabricates recalls or leaks internal URLs/secrets/raw errors.
    """
    settings = get_settings()
    raw_url = (settings.RECALL_API_URL or "").strip()
    if not raw_url:
        return RecallCheckResponse(
            configured=False,
            status="unavailable",
            source_name=None,
            message=(
                "Official recall checking is currently unavailable because no verified official recall feed "
                "(RECALL_API_URL) is configured. Prodexa does not fabricate recall notices."
            ),
            checked_products_count=len(products),
            alerts=[],
        )

    allowed_domains = settings.recall_allowed_domains_list
    url_ok, validated_endpoint, url_reason = validate_recall_url(
        raw_url,
        allowed_domains=allowed_domains,
        resolve_dns=True,
    )
    if not url_ok or not validated_endpoint:
        logger.warning("Rejected RECALL_API_URL configuration (%s)", url_reason)
        return RecallCheckResponse(
            configured=False,
            status="unavailable",
            source_name=None,
            message=(
                "Official recall checking is currently unavailable because the configured recall endpoint "
                "failed security validation. Prodexa does not fabricate recall notices."
            ),
            checked_products_count=len(products),
            alerts=[],
        )

    source_label = (settings.RECALL_SOURCE_NAME or "").strip() or "Configured Official Recall Feed"
    headers = {}
    if (settings.RECALL_API_KEY or "").strip():
        headers["Authorization"] = f"Bearer {settings.RECALL_API_KEY.strip()}"

    matched_alerts: List[Dict[str, Any]] = []
    try:
        with httpx.Client(timeout=8.0, follow_redirects=False) as client:
            for p in products:
                params = {"brand": p.brand, "product": p.name}
                if p.model_number:
                    params["model"] = p.model_number
                resp = client.get(validated_endpoint, params=params, headers=headers)
                if resp.status_code != 200:
                    logger.warning(
                        "Official recall feed returned non-200 status=%s for product_id=%s",
                        resp.status_code,
                        p.id,
                    )
                    return RecallCheckResponse(
                        configured=True,
                        status="unavailable",
                        source_name=source_label,
                        message=(
                            "Configured official recall source returned an error response and is currently "
                            "unavailable. No unverified recall alerts were generated."
                        ),
                        checked_products_count=len(products),
                        alerts=[],
                    )

                try:
                    data = resp.json()
                except ValueError as exc:
                    logger.warning(
                        "Official recall feed returned malformed JSON (%s) for product_id=%s",
                        type(exc).__name__,
                        p.id,
                    )
                    return RecallCheckResponse(
                        configured=True,
                        status="unavailable",
                        source_name=source_label,
                        message=(
                            "Configured official recall source returned an invalid response and is currently "
                            "unavailable. No unverified recall alerts were generated."
                        ),
                        checked_products_count=len(products),
                        alerts=[],
                    )

                structure_ok, items = _extract_items(data)
                if not structure_ok:
                    logger.warning(
                        "Official recall feed returned unexpected JSON structure (%s) for product_id=%s",
                        type(data).__name__,
                        p.id,
                    )
                    return RecallCheckResponse(
                        configured=True,
                        status="unavailable",
                        source_name=source_label,
                        message=(
                            "Configured official recall source returned an unexpected payload structure. "
                            "No unverified recall alerts were generated."
                        ),
                        checked_products_count=len(products),
                        alerts=[],
                    )

                for item in items[:5]:
                    item_ok, parsed_alert = _parse_recall_item(
                        item,
                        product=p,
                        source_label=source_label,
                        allowed_domains=allowed_domains,
                    )
                    if not item_ok:
                        logger.warning(
                            "Official recall feed returned invalid result item for product_id=%s",
                            p.id,
                        )
                        return RecallCheckResponse(
                            configured=True,
                            status="unavailable",
                            source_name=source_label,
                            message=(
                                "Configured official recall source returned malformed recall records. "
                                "No unverified recall alerts were generated."
                            ),
                            checked_products_count=len(products),
                            alerts=[],
                        )
                    if parsed_alert is not None:
                        matched_alerts.append(parsed_alert)

        return RecallCheckResponse(
            configured=True,
            status="checked",
            source_name=source_label,
            message=f"Checked {len(products)} product(s) against {source_label}.",
            checked_products_count=len(products),
            alerts=matched_alerts,
        )
    except httpx.TimeoutException as exc:
        logger.warning("Official recall feed timed out (%s)", type(exc).__name__)
        return RecallCheckResponse(
            configured=True,
            status="unavailable",
            source_name=source_label,
            message=(
                "Configured official recall source timed out and is currently unavailable. "
                "No unverified recall alerts were generated."
            ),
            checked_products_count=len(products),
            alerts=[],
        )
    except httpx.HTTPError as exc:
        logger.warning("Official recall feed HTTP client failure (%s)", type(exc).__name__)
        return RecallCheckResponse(
            configured=True,
            status="unavailable",
            source_name=source_label,
            message=(
                "Configured official recall source could not be reached safely. "
                "No unverified recall alerts were generated."
            ),
            checked_products_count=len(products),
            alerts=[],
        )
    except Exception as exc:
        logger.warning("Official recall feed unexpected error (%s)", type(exc).__name__)
        return RecallCheckResponse(
            configured=True,
            status="unavailable",
            source_name=source_label,
            message=(
                "Configured official recall source encountered an error. "
                "No unverified recall alerts were generated."
            ),
            checked_products_count=len(products),
            alerts=[],
        )

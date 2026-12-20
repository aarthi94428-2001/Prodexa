import ipaddress
import socket
from typing import Iterable, Optional, Tuple
from urllib.parse import urlsplit

DEFAULT_ALLOWED_RECALL_DOMAINS: Tuple[str, ...] = (
    "saferproducts.gov",
    "cpsc.gov",
    "api.fda.gov",
    "fda.gov",
    "api.nhtsa.gov",
    "nhtsa.gov",
    "recalls.gov",
    "ec.europa.eu",
    "bis.gov.in",
    "consumeraffairs.gov.in",
)

_DISALLOWED_HOST_SUFFIXES: Tuple[str, ...] = (
    ".localhost",
    ".local",
    ".internal",
    ".localdomain",
    ".arpa",
    ".lan",
    ".home",
)


def parse_allowed_recall_domains(raw: Optional[str]) -> Tuple[str, ...]:
    if not raw or not raw.strip():
        return DEFAULT_ALLOWED_RECALL_DOMAINS
    domains = tuple(
        d.strip().lower().lstrip("*.").rstrip(".")
        for d in raw.split(",")
        if d and d.strip()
    )
    return domains or DEFAULT_ALLOWED_RECALL_DOMAINS


def is_approved_recall_domain(hostname: str, allowed_domains: Iterable[str]) -> bool:
    host = (hostname or "").strip().lower().rstrip(".")
    if not host:
        return False
    for domain in allowed_domains:
        clean_domain = (domain or "").strip().lower().lstrip("*.").rstrip(".")
        if not clean_domain:
            continue
        if host == clean_domain or host.endswith(f".{clean_domain}"):
            return True
    return False


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        not ip_obj.is_global
        or ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_recall_url(
    raw_url: Optional[str],
    *,
    allowed_domains: Iterable[str],
    resolve_dns: bool = False,
) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Strictly validates a recall endpoint or notice URL:
    - Must be HTTPS with no embedded credentials.
    - Rejects localhost, single-label internal hosts, .local/.internal domains, and IP literals.
    - Enforces domain allowlist membership.
    - Optionally resolves DNS and rejects any private/loopback/link-local/reserved IP target (SSRF guard).
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return False, None, "Recall URL is empty."

    try:
        parsed = urlsplit(cleaned)
    except ValueError:
        return False, None, "Recall URL could not be parsed."

    if parsed.scheme.lower() != "https":
        return False, None, "Only HTTPS URLs are permitted for recall verification."

    if parsed.username or parsed.password:
        return False, None, "Embedded credentials are not permitted in recall URLs."

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname or "." not in hostname:
        return False, None, "Recall URL must specify a valid fully qualified hostname."

    if hostname == "localhost" or any(hostname.endswith(sfx) for sfx in _DISALLOWED_HOST_SUFFIXES):
        return False, None, "Local or internal hostnames are not permitted."

    try:
        ipaddress.ip_address(hostname)
        return False, None, "Direct IP addresses are not permitted for recall URLs."
    except ValueError:
        pass

    if not is_approved_recall_domain(hostname, allowed_domains):
        return False, None, "Hostname is not in the approved official recall domain allowlist."

    if resolve_dns:
        port = parsed.port or 443
        try:
            addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
            for entry in addr_info:
                ip_str = entry[4][0].split("%")[0]
                try:
                    ip_obj = ipaddress.ip_address(ip_str)
                except ValueError:
                    return False, None, "Resolved host address is invalid."
                if _is_disallowed_ip(ip_obj):
                    return False, None, "Resolved address points to a private or internal network."
        except socket.gaierror:
            # Allow outbound client/mocked transport to handle connection resolution failures cleanly.
            pass

    return True, cleaned, None

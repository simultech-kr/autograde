"""Anonymous seat observations using the unmodified R10.49.55 HTTPS probes."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import time

from autograde import operations_portal, operations_probe, operations_public

from .catalog import GUIDANCE, LABELS
from .receipt import canonical


_PORTAL_TIMEOUT = 15.0  # One deadline for both pages, both login routes and all assets.


def _health_code(result: dict, now: float) -> str:
    # operations_public.observe already checks the service contract, HTTP status
    # and status/code pairing. Only a verified transport expiry can pass here.
    code = result.get("code")
    if type(code) is not str or code not in operations_public._REASONS or code not in GUIDANCE:
        return "invalid_response"
    if code != "ok":
        return code
    expiry = result.get("tls_not_after")
    if result.get("state") != "ok" or result.get("http_status") != 200 or type(expiry) is not int:
        return "invalid_response"
    if expiry <= now:
        return "tls_expired"
    if expiry <= now + operations_public.RENEWAL_WINDOW_DAYS * 86400:
        return "certificate_warning"
    return "ok"


def _portal_codes(portal: str, api: str) -> dict[str, str]:
    invalid = dict.fromkeys(operations_portal.CHECKS, "invalid_response")
    try:
        results = operations_portal.inspect_portal(portal, api, timeout=_PORTAL_TIMEOUT)
        if type(results) is not dict or results.keys() != invalid.keys():
            return invalid
        return {key: results[key] if type(results[key]) is str and results[key] in GUIDANCE else "invalid_response"
                for key in invalid}
    except Exception:
        # Never include peer data or local exception text in a seat receipt.
        return invalid


def observe(portal: str, api: str) -> dict[str, str]:
    """Check two CLI-validated HTTPS origins. Return only the ten fixed codes."""
    # The server-side probes also support local HTTP. A seat never does.
    try:
        if portal == api or not all(type(url) is str and canonical(url) == url for url in (portal, api)):
            return dict.fromkeys(LABELS, "invalid_target")
    except ValueError:
        return dict.fromkeys(LABELS, "invalid_target")

    try:
        targets = operations_public.public_targets(portal, api)
        # Each call waits at most PROBE_TIMEOUT for a daemon DNS/TLS worker.
        # Overlap the four independent health probes with the portal deadline.
        with ThreadPoolExecutor(max_workers=4) as pool:
            pending = {key: pool.submit(operations_public.observe, url, expected,
                                        operations_probe.probe_health, configured=True)
                       for key, url, expected in targets}
            pages = _portal_codes(portal, api)
        now = time.time()
        codes = {key: _health_code(future.result(), now) for key, future in pending.items()}
        codes.update(pages)
    except Exception:
        return dict.fromkeys(LABELS, "invalid_response")
    return codes if codes.keys() == LABELS.keys() else dict.fromkeys(LABELS, "invalid_response")

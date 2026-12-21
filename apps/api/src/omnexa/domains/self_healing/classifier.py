"""Classify AI-provider failures and map them to recovery / owner actions.

Self-healing can only fix what code can fix. Every error class either
has a safe automatic recovery (retry, circuit-breaker probe, model
fallback) or an exact owner action (paste a key, finish onboarding).
Nothing here ever fabricates a healthy state.
"""

from enum import StrEnum


class ErrorClass(StrEnum):
    OK = "ok"
    UNREACHABLE = "unreachable"
    TIMEOUT = "timeout"
    AUTH = "auth"
    NO_MODEL = "no_model"
    RATE_LIMITED = "rate_limited"
    SERVER_ERROR = "server_error"
    NOT_CONFIGURED = "not_configured"
    UNKNOWN = "unknown"


# Classes where retrying / probing again can plausibly succeed.
TRANSIENT = frozenset(
    {ErrorClass.UNREACHABLE, ErrorClass.TIMEOUT, ErrorClass.RATE_LIMITED, ErrorClass.SERVER_ERROR}
)

OWNER_ACTIONS: dict[ErrorClass, str] = {
    ErrorClass.AUTH: (
        "OmniRoute rejected the gateway key. Open the OmniRoute dashboard, "
        "create/copy a gateway API key, paste it in Render > omnexa-api > "
        "Environment as OMNIROUTE_API_KEY, then redeploy the API. "
        "OMNEXA cannot enter passwords or keys for you."
    ),
    ErrorClass.NO_MODEL: (
        "OmniRoute answered but has no model/provider connected. Open the "
        "OmniRoute dashboard, finish onboarding if shown, connect a free "
        "provider, then run diagnosis again."
    ),
    ErrorClass.NOT_CONFIGURED: (
        "No AI provider is configured. Set AI_PROVIDER=omniroute and "
        "OMNIROUTE_BASE_URL (and OMNIROUTE_API_KEY if the dashboard has a "
        "key) in Render > omnexa-api > Environment, then redeploy."
    ),
    ErrorClass.UNREACHABLE: (
        "OmniRoute did not answer. Check the omnexa-omniroute service is "
        "deployed/awake in Render (free services sleep and their disk "
        "resets on redeploy; a paid disk keeps onboarding). OMNEXA keeps "
        "retrying automatically with backoff."
    ),
}


def classify_http_status(status_code: int, body: str = "") -> ErrorClass:
    if status_code == 200:
        return ErrorClass.OK
    if status_code in (401, 403):
        return ErrorClass.AUTH
    if status_code == 404:
        return ErrorClass.NO_MODEL
    if status_code == 429:
        return ErrorClass.RATE_LIMITED
    if status_code >= 500:
        return ErrorClass.SERVER_ERROR
    return ErrorClass.UNKNOWN


def classify_exception(exc: BaseException) -> ErrorClass:
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    if "timeout" in name or "timed out" in text:
        return ErrorClass.TIMEOUT
    if any(k in name for k in ("connect", "network", "dns")) or "connection" in text:
        return ErrorClass.UNREACHABLE
    code = getattr(exc, "code", "")
    if "auth" in str(code):
        return ErrorClass.AUTH
    if "not_configured" in str(code):
        return ErrorClass.NOT_CONFIGURED
    if "rate" in str(code):
        return ErrorClass.RATE_LIMITED
    if "timeout" in str(code):
        return ErrorClass.TIMEOUT
    if "unavailable" in str(code) or "busy" in str(code):
        return ErrorClass.SERVER_ERROR
    return ErrorClass.UNKNOWN


def owner_action(error_class: ErrorClass) -> str | None:
    return OWNER_ACTIONS.get(error_class)

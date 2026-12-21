"""Provider watchdog + self-diagnosis sub-agent.

The watchdog is a background sub-agent: it probes the AI provider
(OmniRoute by design), classifies failures, applies safe automatic
recovery (retry with backoff, circuit breaker + half-open probe,
fallback to a model the gateway actually lists, clearing stale
breaker state on recovery) and persists incidents. When only the
owner can fix it (key, onboarding, Render), it records the exact
owner action instead of pretending success.

Diagnosis runs as a sub-agent task: deterministic checks of config,
database, provider probe and recent incidents, optionally delegated
through the existing P14 agent delegation when a parent run is given.
It never needs the provider to be up to diagnose why it is down.
"""

import asyncio
import contextlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings
from omnexa.domains.self_healing.circuit import CircuitBreaker
from omnexa.domains.self_healing.classifier import (
    TRANSIENT,
    ErrorClass,
    classify_exception,
    classify_http_status,
    owner_action,
)
from omnexa.domains.self_healing.models import SelfHealingIncident


@dataclass
class ProbeResult:
    ok: bool
    error_class: ErrorClass
    detail: str
    models: list[str] = field(default_factory=list)
    latency_ms: float | None = None


def provider_config(cfg: Settings) -> tuple[str, str, str, str]:
    """(provider, base_url, api_key, model) with AI_* overriding OmniRoute_*."""
    provider = (cfg.ai_provider or "").strip().lower()
    base_url = (cfg.ai_base_url or "").strip()
    api_key = (cfg.ai_api_key or "").strip()
    model = (cfg.ai_model or "").strip()
    if provider == "omniroute":
        base_url = base_url or (cfg.omniroute_base_url or "").strip()
        api_key = api_key or (cfg.omniroute_api_key or "").strip()
        model = model or (cfg.omniroute_model or "").strip()
    return provider, base_url, api_key, model


async def probe_provider(
    cfg: Settings, *, client: httpx.AsyncClient | None = None, timeout: float = 3.0
) -> ProbeResult:
    provider, base_url, api_key, _model = provider_config(cfg)
    if not provider or provider == "test":
        return ProbeResult(
            False,
            ErrorClass.NOT_CONFIGURED,
            "No real AI provider configured"
            if cfg.is_production
            else "No real AI provider configured; development test adapter in use",
        )
    if not base_url:
        return ProbeResult(False, ErrorClass.NOT_CONFIGURED, f"{provider} has no base URL")
    host = urlparse(base_url).hostname or "unknown"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    own = client is None
    http = client or httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False)
    started = asyncio.get_event_loop().time()
    try:
        response = await http.get(f"{base_url.rstrip('/')}/models", headers=headers)
    except httpx.TimeoutException:
        return ProbeResult(False, ErrorClass.TIMEOUT, f"{provider} at {host} timed out")
    except httpx.RequestError as exc:
        return ProbeResult(
            False,
            classify_exception(exc),
            f"{provider} at {host} unreachable: {type(exc).__name__}",
        )
    finally:
        if own:
            await http.aclose()
    latency = round((asyncio.get_event_loop().time() - started) * 1000, 2)
    error_class = classify_http_status(response.status_code, response.text[:200])
    if error_class is not ErrorClass.OK:
        hint = " (gateway key missing or wrong)" if error_class is ErrorClass.AUTH else ""
        return ProbeResult(
            False,
            error_class,
            f"{provider} at {host} HTTP {response.status_code}{hint}",
            latency_ms=latency,
        )
    models: list[str] = []
    with contextlib.suppress(Exception):
        data = response.json()
        models = [str(item.get("id")) for item in data.get("data", []) if item.get("id")]
    if provider == "omniroute" and not models:
        return ProbeResult(
            False,
            ErrorClass.NO_MODEL,
            f"OmniRoute at {host} reachable but lists no models",
            latency_ms=latency,
        )
    return ProbeResult(True, ErrorClass.OK, f"{provider} reachable at {host}", models, latency)


class ProviderWatchdog:
    """Background sub-agent monitoring + auto-recovering the provider."""

    def __init__(self, cfg: Settings, *, session_factory: Any = None) -> None:
        self.cfg = cfg
        self.session_factory = session_factory
        self.breaker = CircuitBreaker()
        self.last_probe: ProbeResult | None = None
        self.last_checked_at: datetime | None = None
        self.last_auto_fix: str | None = None
        self.last_good_model: str | None = None
        self.runtime_model_override: str | None = None
        self._task: asyncio.Task[None] | None = None

    async def check_once(self, *, retries: int = 2, base_delay: float = 0.5) -> ProbeResult:
        """Probe with retry/backoff on transient errors; record incident."""
        provider, _base, _key, model = provider_config(self.cfg)
        result = await probe_provider(self.cfg)
        attempt = 0
        while not result.ok and result.error_class in TRANSIENT and attempt < retries:
            attempt += 1
            await asyncio.sleep(base_delay * (2 ** (attempt - 1)))
            result = await probe_provider(self.cfg)
            if result.ok:
                self.last_auto_fix = f"Recovered after {attempt} retry(ies) with backoff"
        self.last_probe = result
        self.last_checked_at = datetime.now(UTC)
        if result.ok:
            if self.breaker.state.value != "closed":
                self.last_auto_fix = "Provider recovered; cleared stale circuit-breaker state"
            self.breaker.record_success()
            # Fallback model auto-fix: configured model not listed by the
            # gateway but others are -> route to a listed model at runtime.
            if model and result.models and model not in result.models and model != "auto":
                self.runtime_model_override = result.models[0]
                self.last_auto_fix = (
                    f"Configured model '{model}' not listed by gateway; "
                    f"fell back to '{result.models[0]}'"
                )
            self.last_good_model = self.runtime_model_override or model or self.last_good_model
            await self._resolve_open_incidents(provider)
        else:
            self.breaker.record_failure()
            await self._record_incident(provider, result)
        return result

    async def _record_incident(self, provider: str, result: ProbeResult) -> None:
        if self.session_factory is None:
            return
        with contextlib.suppress(Exception):
            async with self.session_factory() as session:
                existing = await session.scalar(
                    select(SelfHealingIncident)
                    .where(
                        SelfHealingIncident.provider == provider,
                        SelfHealingIncident.error_class == result.error_class.value,
                        SelfHealingIncident.status == "open",
                    )
                    .limit(1)
                )
                if existing is None:
                    session.add(
                        SelfHealingIncident(
                            provider=provider,
                            error_class=result.error_class.value,
                            detail=result.detail,
                            root_cause=result.detail,
                            auto_fix=self.last_auto_fix,
                            owner_action=owner_action(result.error_class),
                        )
                    )
                    await session.commit()

    async def _resolve_open_incidents(self, provider: str) -> None:
        if self.session_factory is None:
            return
        with contextlib.suppress(Exception):
            async with self.session_factory() as session:
                rows = (
                    await session.scalars(
                        select(SelfHealingIncident).where(
                            SelfHealingIncident.provider == provider,
                            SelfHealingIncident.status == "open",
                        )
                    )
                ).all()
                for row in rows:
                    row.status = "resolved"
                    row.resolved_at = datetime.now(UTC)
                    row.auto_fix = self.last_auto_fix or "Provider probe succeeded again"
                await session.commit()

    async def run_forever(self, interval_seconds: float = 60.0) -> None:
        while True:
            with contextlib.suppress(Exception):
                await self.check_once()
            await asyncio.sleep(interval_seconds)

    def start(self, interval_seconds: float = 60.0) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self.run_forever(interval_seconds))

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def status(self) -> dict[str, Any]:
        provider, base_url, _key, _model = provider_config(self.cfg)
        probe = self.last_probe
        host = urlparse(base_url).hostname if base_url else None
        guidance = f"https://{host}" if host and provider == "omniroute" else None
        return {
            "status": "healthy" if probe and probe.ok else "degraded" if probe else "unknown",
            "provider": provider or None,
            "error_class": probe.error_class.value if probe and not probe.ok else None,
            "detail": probe.detail if probe else "Not checked yet; run diagnosis",
            "owner_action": owner_action(probe.error_class) if probe and not probe.ok else None,
            "guidance_url": guidance,
            "circuit_state": self.breaker.state.value,
            "last_checked_at": self.last_checked_at.isoformat() if self.last_checked_at else None,
            "last_auto_fix": self.last_auto_fix,
            "runtime_model_override": self.runtime_model_override,
            "last_incident": None,
        }


async def diagnose(
    cfg: Settings,
    watchdog: ProviderWatchdog,
    *,
    session: AsyncSession | None = None,
    trigger: str = "manual",
) -> dict[str, Any]:
    """Self-diagnosis sub-agent: config, DB, provider, recent incidents."""
    steps: list[dict[str, Any]] = []
    provider, base_url, api_key, model = provider_config(cfg)
    steps.append(
        {
            "check": "config",
            "ok": bool(provider and base_url),
            "detail": f"provider={provider or 'unset'} model={model or 'unset'} "
            f"key={'set' if api_key else 'empty'} host={urlparse(base_url).hostname}",
        }
    )
    if session is not None:
        try:
            await session.execute(text("SELECT 1"))
            steps.append({"check": "database", "ok": True, "detail": "SELECT 1 ok"})
        except Exception as exc:  # noqa: BLE001 - diagnosis reports, never raises
            steps.append({"check": "database", "ok": False, "detail": type(exc).__name__})
    result = await watchdog.check_once()
    steps.append(
        {
            "check": "provider_probe",
            "ok": result.ok,
            "detail": result.detail,
            "error_class": result.error_class.value,
            "models": result.models[:10],
        }
    )
    incident: dict[str, Any] | None = None
    if session is not None:
        with contextlib.suppress(Exception):
            row = await session.scalar(
                select(SelfHealingIncident).order_by(SelfHealingIncident.created_at.desc()).limit(1)
            )
            if row is not None:
                if result.ok and row.status == "open":
                    row.status = "resolved"
                    row.resolved_at = datetime.now(UTC)
                row.diagnostic_steps = steps
                row.auto_fix = watchdog.last_auto_fix or row.auto_fix
                await session.commit()
                incident = row.to_dict()
    status = watchdog.status()
    status["last_incident"] = incident
    status["diagnostic_steps"] = steps
    status["trigger"] = trigger
    status["root_cause"] = None if result.ok else result.detail
    return status


_watchdog: ProviderWatchdog | None = None


def get_watchdog(cfg: Settings) -> ProviderWatchdog:
    global _watchdog
    if _watchdog is None:
        from omnexa.db.session import get_session_factory

        _watchdog = ProviderWatchdog(cfg, session_factory=get_session_factory())
    return _watchdog

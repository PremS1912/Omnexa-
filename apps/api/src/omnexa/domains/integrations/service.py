"""Integration lifecycle, approval, execution, and audit service."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from urllib.parse import urlparse
from uuid import UUID, uuid4

import jsonschema
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import settings
from omnexa.domains.auth.models import OrganizationMembership
from omnexa.domains.integrations.credentials import (
    CredentialCipher,
    parse_key_versions,
    stable_hash,
)
from omnexa.domains.integrations.exceptions import (
    ActionValidationFailed,
    ApprovalExpired,
    ApprovalRequired,
    ConnectionInactive,
    IdempotencyConflict,
    IntegrationNotFound,
    OAuthRedirectUriInvalid,
    ProviderAuthenticationError,
    WebhookEventNotFound,
)
from omnexa.domains.integrations.executor import IntegrationExecutor, generate_pkce_pair
from omnexa.domains.integrations.models import (
    IntegrationActionApproval,
    IntegrationActionIdempotency,
    IntegrationAuditRecord,
    IntegrationConnection,
    IntegrationDefinition,
    IntegrationOAuthState,
)
from omnexa.domains.integrations.registry import IntegrationRegistry, get_registry
from omnexa.domains.integrations.repository import IntegrationRepository
from omnexa.domains.jobs.schemas import JobCreate, JobResponse
from omnexa.domains.jobs.service import JobsService

# OAuth client credential settings per provider (P17/P19); see
# provider_availability() below.
_PROVIDER_CREDENTIAL_FIELDS: dict[str, tuple[str, str]] = {
    "github": ("github_client_id", "github_client_secret"),
    "slack": ("slack_client_id", "slack_client_secret"),
    "salesforce": ("salesforce_client_id", "salesforce_client_secret"),
    "certinia": ("certinia_client_id", "certinia_client_secret"),
    "google_search_console": (
        "google_search_console_client_id",
        "google_search_console_client_secret",
    ),
    "google_analytics": ("google_analytics_client_id", "google_analytics_client_secret"),
}


def provider_availability(integration_key: str) -> tuple[bool, str | None]:
    """(configured, unavailable_reason) from operator OAuth config.

    Only env var *names* are reported, never values.
    """
    fields = _PROVIDER_CREDENTIAL_FIELDS.get(integration_key)
    if fields is None:
        return False, f"Unknown integration provider {integration_key!r}"
    missing = [f.upper() for f in fields if not str(getattr(settings, f, "") or "").strip()]
    if missing:
        return False, (
            f"{integration_key} OAuth client is not configured "
            f"(set {' and '.join(missing)}); live data is unavailable"
        )
    return True, None


class IntegrationService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        registry: IntegrationRegistry | None = None,
        cipher: CredentialCipher | None = None,
        executor: IntegrationExecutor | None = None,
        jobs_service: JobsService | None = None,
    ) -> None:
        self.session = session
        self.repository = IntegrationRepository(session)
        self.registry = registry or get_registry()
        self.cipher = cipher or CredentialCipher(
            key_versions=parse_key_versions(settings.integration_encryption_key_versions)
        )
        self.executor = executor or IntegrationExecutor(self.registry)
        self.jobs_service = jobs_service or JobsService(session)

    async def ensure_definitions(self) -> None:
        for registered in self.registry.list_definitions():
            if await self.repository.find_definition(registered.key) is not None:
                continue
            definition = IntegrationDefinition(
                key=registered.key,
                display_name=registered.display_name,
                authentication_type=registered.authentication_type.value,
                scopes=list(registered.scopes),
                capabilities={key: risk.value for key, risk in registered.capabilities.items()},
                rate_limits=dict(registered.rate_limits),
                webhook_support=registered.webhook_support,
                documentation_url=registered.documentation_url,
            )
            try:
                await self.repository.create_definition(definition)
            except IntegrityError:
                await self.session.rollback()

    async def list_definitions(self) -> list[IntegrationDefinition]:
        await self.ensure_definitions()
        return await self.repository.list_definitions()

    async def create_connection(
        self,
        organization_id: UUID,
        integration_key: str,
        name: str,
    ) -> IntegrationConnection:
        await self.ensure_definitions()
        definition = await self.repository.get_definition(integration_key)
        connection = IntegrationConnection(
            organization_id=organization_id,
            definition_id=definition.id,
            name=name,
            status="pending",
            encrypted_credentials={},
            credential_key_version=self.cipher.version,
            scopes=list(definition.scopes),
        )
        return await self.repository.create_connection(connection)

    async def start_oauth(
        self,
        organization_id: UUID,
        integration_key: str,
        name: str,
        redirect_uri: str | None,
        *,
        pkce: bool = True,
    ) -> tuple[IntegrationConnection, str]:
        await self.ensure_definitions()
        definition = await self.repository.get_definition(integration_key)
        adapter = self.registry.get_adapter(integration_key)
        callback_uri = self._validate_redirect_uri(integration_key, redirect_uri)
        state = uuid4().hex
        pkce_verifier = None
        code_challenge = None
        if pkce:
            pkce_verifier, code_challenge = generate_pkce_pair()
        # Fail closed BEFORE persisting: an unconfigured provider
        # raises here, leaving no orphan pending connection/state.
        authorization_url = adapter.authorization_url(
            state, callback_uri, pkce=pkce, code_challenge=code_challenge
        )
        connection = await self.create_connection(organization_id, integration_key, name)
        state_record = IntegrationOAuthState(
            organization_id=organization_id,
            connection_id=connection.id,
            definition_id=definition.id,
            state_hash=stable_hash(state),
            redirect_uri=callback_uri,
            pkce=pkce,
            # Encrypted at rest (never plaintext): the verifier is a
            # credential for the token exchange.
            pkce_verifier=(
                json.dumps(self.cipher.encrypt({"pkce_verifier": pkce_verifier}))
                if pkce_verifier
                else None
            ),
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=10),
        )
        await self.repository.create_oauth_state(state_record)
        return connection, authorization_url

    def _decrypt_pkce_verifier(self, state_record: IntegrationOAuthState) -> str | None:
        stored = state_record.pkce_verifier
        if not stored:
            return None
        try:
            envelope = json.loads(stored)
        except ValueError:
            return stored  # legacy plaintext (10-minute in-flight states)
        if isinstance(envelope, dict) and "ciphertext" in envelope:
            decrypted = self.cipher.decrypt(envelope)
            value = decrypted.get("pkce_verifier")
            return str(value) if value else None
        return stored

    async def _exchange_oauth_code(
        self,
        adapter: Any,
        state: str,
        state_record: IntegrationOAuthState,
        code: str,
    ) -> dict[str, Any]:
        verifier = self._decrypt_pkce_verifier(state_record) if state_record.pkce else None
        try:
            return cast(
                dict[str, Any],
                await adapter.exchange_code(
                    code,
                    state_record.redirect_uri,
                    state=state,
                    pkce_verifier=verifier,
                ),
            )
        except TypeError as exc:
            if "pkce_verifier" not in str(exc) and "state" not in str(exc):
                raise
            return cast(
                dict[str, Any],
                await adapter.exchange_code(code, state_record.redirect_uri),
            )

    async def _complete_claimed_oauth(
        self,
        state: str,
        state_record: IntegrationOAuthState,
        code: str,
    ) -> IntegrationConnection:
        definition = await self.repository.get_definition_by_id(state_record.definition_id)
        adapter = self.registry.get_adapter(definition.key)
        if definition.key != adapter.key:
            raise IntegrationNotFound()
        self._validate_redirect_uri(definition.key, state_record.redirect_uri)
        if state_record.pkce and not state_record.pkce_verifier:
            raise IntegrationNotFound()
        connection = await self.repository.get_connection(
            state_record.organization_id, state_record.connection_id
        )
        if connection.definition_id != state_record.definition_id:
            raise IntegrationNotFound()
        credentials = await self._exchange_oauth_code(adapter, state, state_record, code)
        returned_scopes = {str(scope) for scope in credentials.get("scope", [])}
        allowed_scopes = set(definition.scopes)
        if not returned_scopes or not returned_scopes.issubset(allowed_scopes):
            raise ProviderAuthenticationError(message="Provider OAuth scope validation failed")
        credentials = dict(credentials)
        # Global webhook/signing secrets are NOT copied into each
        # connection's credentials (one connection leak would expose
        # the global secret); they are injected from settings at
        # webhook verification time instead.
        credentials.pop("webhook_secret", None)
        credentials.pop("signing_secret", None)
        connection.encrypted_credentials = self.cipher.encrypt(credentials)
        connection.credential_key_version = self.cipher.version
        connection.status = "active"
        connection.provider_account_id = self._provider_account_id(credentials)
        connection.scopes = [scope for scope in definition.scopes if scope in returned_scopes]
        connection.expires_at = self._credential_expiry(credentials)
        await self.repository.consume_oauth_state(state_record)
        await self._audit(
            state_record.organization_id,
            connection,
            "connection.authorize",
            "ok",
            None,
            None,
        )
        return connection

    async def complete_oauth(
        self,
        organization_id: UUID,
        state: str,
        code: str,
    ) -> IntegrationConnection:
        state_hash = stable_hash(state)
        claim = getattr(self.repository, "claim_oauth_state", None)
        if claim is None:
            state_record = await self.repository.get_oauth_state(organization_id, state_hash)
            if state_record is None:
                raise IntegrationNotFound()
        else:
            state_record = await claim(organization_id, state_hash)
        if state_record is None:
            raise IntegrationNotFound()
        return await self._complete_claimed_oauth(state, state_record, code)

    async def complete_oauth_from_state(
        self,
        state: str,
        code: str,
    ) -> IntegrationConnection:
        state_hash = stable_hash(state)
        claim = getattr(self.repository, "claim_oauth_state_by_hash", None)
        if claim is None:
            state_record = await self.repository.get_oauth_state_by_hash(state_hash)
            if state_record is None:
                raise IntegrationNotFound()
        else:
            state_record = await claim(state_hash)
        if state_record is None:
            raise IntegrationNotFound()
        return await self._complete_claimed_oauth(state, state_record, code)

    async def revoke_connection(
        self,
        organization_id: UUID,
        connection_id: UUID,
    ) -> IntegrationConnection:
        connection = await self.repository.revoke_connection(
            organization_id,
            connection_id,
            datetime.now(UTC).replace(tzinfo=None),
        )
        await self._audit(
            organization_id,
            connection,
            "connection.revoke",
            "ok",
            None,
            None,
        )
        return connection

    async def create_approval(
        self,
        organization_id: UUID,
        connection_id: UUID,
        action_key: str,
        arguments: dict[str, Any],
        expires_in_seconds: int = 300,
        requested_by_user_id: UUID | None = None,
    ) -> IntegrationActionApproval:
        connection = await self.repository.get_connection(organization_id, connection_id)
        self._require_active(connection)
        integration_key = await self._integration_key_for_connection(connection)
        action = self.registry.get_action(integration_key, action_key)
        if not action.requires_approval:
            raise ApprovalRequired()
        now = datetime.now(UTC).replace(tzinfo=None)
        approval = IntegrationActionApproval(
            organization_id=organization_id,
            connection_id=connection_id,
            action_key=action_key,
            arguments_hash=stable_hash(arguments),
            requested_by_user_id=requested_by_user_id,
            status="pending",
            expires_at=now + timedelta(seconds=expires_in_seconds),
        )
        return await self.repository.create_approval(approval)

    async def decide_approval(
        self,
        organization_id: UUID,
        approval_id: UUID,
        approved: bool,
        actor_user_id: UUID | None,
        *,
        is_admin: bool = False,
    ) -> IntegrationActionApproval:
        approval = await self.repository.get_approval(organization_id, approval_id)
        if approval.status != "pending":
            raise ApprovalExpired()
        # Separation of duties + admin/owner role (wires the previously
        # dead _require_approval_admin). is_admin is a trusted internal
        # override only; routes never set it.
        if not is_admin:
            if actor_user_id is None or actor_user_id == approval.requested_by_user_id:
                raise ApprovalExpired()
            await self._require_approval_admin(organization_id, actor_user_id, None)
        approval.status = "approved" if approved else "rejected"
        approval.approved_by = actor_user_id if approved else None
        approval.approved_at = datetime.now(UTC).replace(tzinfo=None) if approved else None
        await self._audit(
            organization_id,
            None,
            f"approval.{approval.status}",
            approval.status,
            approval.arguments_hash,
            None,
            connection_id=approval.connection_id,
        )
        return approval

    async def execute(
        self,
        organization_id: UUID,
        connection_id: UUID,
        action_key: str,
        arguments: dict[str, Any],
        *,
        actor_user_id: UUID | None = None,
        approval_id: UUID | None = None,
        idempotency_key: str | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> dict[str, Any]:
        connection = await self.repository.get_connection(organization_id, connection_id)
        self._require_active(connection)
        integration_key = await self._integration_key_for_connection(connection)
        action = self.registry.get_action(integration_key, action_key)
        self._validate_input(action, arguments)
        if action.requires_approval:
            approval = None
            if approval_id is not None:
                approval = await self.repository.get_approval(organization_id, approval_id)
            else:
                approval = await self.repository.find_approval(
                    organization_id,
                    connection_id,
                    action_key,
                    stable_hash(arguments),
                )
            if approval is None or approval.connection_id != connection_id:
                raise ApprovalRequired()
            if approval.organization_id != organization_id:
                raise ApprovalExpired()
            if approval.action_key != action_key or approval.arguments_hash != stable_hash(
                arguments
            ):
                # An approval is bound to the exact action + arguments.
                raise ApprovalExpired()
            if approval.status != "approved" or approval.expires_at <= datetime.now(UTC).replace(
                tzinfo=None
            ):
                raise ApprovalExpired()
            # Consume exactly once, atomically: a second execute with
            # the same approval (even concurrently) fails here.
            consumed = await self.session.execute(
                update(IntegrationActionApproval)
                .where(
                    IntegrationActionApproval.id == approval.id,
                    IntegrationActionApproval.status == "approved",
                )
                .values(status="consumed")
            )
            if consumed.rowcount != 1:  # type: ignore[attr-defined]
                raise ApprovalExpired()
            await self.session.flush()

        arguments_hash = stable_hash(arguments)
        idempotency_record: IntegrationActionIdempotency | None = None
        if idempotency_key:
            existing = await self.repository.get_idempotency(organization_id, idempotency_key)
            if existing is not None:
                self._validate_idempotency_record(
                    existing,
                    connection_id,
                    action_key,
                    arguments_hash,
                )
                if existing.status == "failed":
                    raise IdempotencyConflict()
                return {"status": "duplicate", "result": {"idempotency_key": idempotency_key}}
            idempotency_record = IntegrationActionIdempotency(
                organization_id=organization_id,
                idempotency_key=idempotency_key,
                connection_id=connection_id,
                action_key=action_key,
                arguments_hash=arguments_hash,
                status="processing",
            )
            try:
                await self.repository.create_idempotency(idempotency_record)
            except IntegrityError as exc:
                await self.session.rollback()
                existing = await self.repository.get_idempotency(
                    organization_id,
                    idempotency_key,
                )
                if existing is None:
                    raise
                self._validate_idempotency_record(
                    existing,
                    connection_id,
                    action_key,
                    arguments_hash,
                )
                if existing.status == "failed":
                    raise IdempotencyConflict() from exc
                return {"status": "duplicate", "result": {"idempotency_key": idempotency_key}}

        try:
            credentials = self.cipher.decrypt(connection.encrypted_credentials)
            if self._credentials_need_refresh(credentials):
                credentials = await self.registry.get_adapter(integration_key).refresh(credentials)
                connection.encrypted_credentials = self.cipher.encrypt(credentials)
            result = await self.executor.execute(
                integration_key,
                str(connection_id),
                action_key,
                arguments,
                credentials,
                cancel_event=cancel_event,
            )
        except Exception as exc:
            if idempotency_record is not None:
                await self.repository.update_idempotency(
                    idempotency_record,
                    status="failed",
                    error_code=getattr(exc, "code", "integration.provider_error"),
                    completed_at=datetime.now(UTC).replace(tzinfo=None),
                )
            await self._audit(
                organization_id,
                connection,
                action_key,
                "failed",
                arguments_hash,
                None,
                error_code=getattr(exc, "code", "integration.provider_error"),
                actor_user_id=actor_user_id,
            )
            raise

        if idempotency_record is not None:
            await self.repository.update_idempotency(
                idempotency_record,
                status="completed",
                result_hash=stable_hash(result),
                completed_at=datetime.now(UTC).replace(tzinfo=None),
            )
        await self._audit(
            organization_id,
            connection,
            action_key,
            "ok",
            arguments_hash,
            stable_hash(result),
            actor_user_id=actor_user_id,
        )
        return {"status": "ok", "result": result}

    async def process_webhook_event(
        self,
        organization_id: UUID,
        provider_event_id: str,
    ) -> dict[str, Any]:
        event = await self.repository.get_webhook_event(organization_id, provider_event_id)
        if event is None:
            raise WebhookEventNotFound()
        if event.status == "processed":
            return {"status": "duplicate", "event_id": provider_event_id}
        connection = await self.repository.get_connection(organization_id, event.connection_id)
        definition = await self.repository.get_definition_by_id(event.definition_id)
        if connection.definition_id != definition.id:
            raise WebhookEventNotFound()
        await self.repository.mark_webhook_processed(event)
        await self._audit(
            organization_id,
            connection,
            "webhook.process",
            "ok",
            event.payload_hash,
            None,
        )
        return {"status": "processed", "event_id": provider_event_id}

    async def enqueue_webhook_job(
        self,
        organization_id: UUID,
        connection_id: UUID,
        integration_key: str,
        event_id: str,
        normalized_event: dict[str, Any],
    ) -> JobResponse:
        return await self.jobs_service.create_job(
            organization_id,
            JobCreate(
                type="integration.webhook",
                payload={
                    "connection_id": str(connection_id),
                    "integration_key": integration_key,
                    "event_id": event_id,
                    "normalized_event": normalized_event,
                },
                idempotency_key=f"webhook:{integration_key}:{event_id}",
            ),
        )

    async def list_audit(
        self,
        organization_id: UUID,
        limit: int = 100,
    ) -> list[IntegrationAuditRecord]:
        return await self.repository.list_audit(organization_id, limit)

    @staticmethod
    def _configured_redirect_uri(integration_key: str) -> str:
        if integration_key == "github":
            return settings.github_redirect_uri
        if integration_key == "slack":
            return settings.slack_redirect_uri
        if integration_key == "salesforce":
            return settings.salesforce_redirect_uri
        if integration_key == "certinia":
            return settings.certinia_redirect_uri
        return ""

    def _validate_redirect_uri(self, integration_key: str, redirect_uri: str | None) -> str:
        configured = self._configured_redirect_uri(integration_key)
        if not redirect_uri or redirect_uri != configured:
            raise OAuthRedirectUriInvalid()
        try:
            parsed = urlparse(redirect_uri)
        except ValueError as exc:
            raise OAuthRedirectUriInvalid() from exc
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise OAuthRedirectUriInvalid()
        try:
            if parsed.port not in {None, 443}:
                raise OAuthRedirectUriInvalid()
        except ValueError as exc:
            raise OAuthRedirectUriInvalid() from exc
        return redirect_uri

    async def _integration_key_for_connection(self, connection: IntegrationConnection) -> str:
        definition = await self.repository.get_definition_by_id(connection.definition_id)
        return definition.key

    async def _require_approval_admin(
        self,
        organization_id: UUID,
        actor_user_id: UUID,
        actor_role: str | None,
    ) -> None:
        if actor_role is None:
            result = await self.session.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.user_id == actor_user_id,
                    OrganizationMembership.organization_id == organization_id,
                )
            )
            membership = result.scalar_one_or_none()
            actor_role = membership.role if membership is not None else ""
        if actor_role not in {"owner", "admin"}:
            raise ApprovalExpired()

    @staticmethod
    def _provider_account_id(credentials: dict[str, Any]) -> str | None:
        github_user = credentials.get("user")
        if isinstance(github_user, dict):
            value = github_user.get("id") or github_user.get("login")
            if value:
                return str(value)
        slack_team = credentials.get("team")
        if isinstance(slack_team, dict):
            value = slack_team.get("id")
            if value:
                return str(value)
        salesforce_id = credentials.get("id")
        if isinstance(salesforce_id, str) and salesforce_id.startswith("https://"):
            parts = [p for p in salesforce_id.split("/") if p]
            if len(parts) >= 2:
                return parts[-2] + "/" + parts[-1]
        value = (
            credentials.get("account_id")
            or credentials.get("organization_id")
            or credentials.get("user_id")
            or credentials.get("team_id")
            or credentials.get("id")
        )
        return str(value) if value else None

    @staticmethod
    def _validate_idempotency_record(
        record: IntegrationActionIdempotency,
        connection_id: UUID,
        action_key: str,
        arguments_hash: str,
    ) -> None:
        if (
            record.connection_id != connection_id
            or record.action_key != action_key
            or record.arguments_hash != arguments_hash
        ):
            raise IdempotencyConflict()

    @staticmethod
    def _require_active(connection: IntegrationConnection) -> None:
        if connection.status != "active" or connection.revoked_at is not None:
            raise ConnectionInactive()

    @staticmethod
    def _validate_input(action: Any, arguments: dict[str, Any]) -> None:
        try:
            jsonschema.validate(arguments, action.input_schema)
        except jsonschema.ValidationError as exc:
            raise ActionValidationFailed(message=exc.message) from exc

    @staticmethod
    def _credentials_need_refresh(credentials: dict[str, Any]) -> bool:
        expires_at = credentials.get("expires_at")
        if not expires_at:
            return False
        try:
            expiry = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
        except ValueError:
            return False
        return expiry <= datetime.now(UTC) + timedelta(minutes=5)

    @staticmethod
    def _credential_expiry(credentials: dict[str, Any]) -> datetime | None:
        value = credentials.get("expires_at") or credentials.get("expires_in")
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return datetime.now(UTC) + timedelta(seconds=float(value))
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None

    async def _audit(
        self,
        organization_id: UUID,
        connection: IntegrationConnection | None,
        action_key: str,
        status: str,
        arguments_hash: str | None,
        result_hash: str | None,
        *,
        error_code: str | None = None,
        actor_user_id: UUID | None = None,
        connection_id: UUID | None = None,
    ) -> None:
        await self.repository.create_audit(
            IntegrationAuditRecord(
                organization_id=organization_id,
                connection_id=connection_id or (connection.id if connection else None),
                actor_user_id=actor_user_id,
                action_key=action_key,
                status=status,
                arguments_hash=arguments_hash,
                result_hash=result_hash,
                error_code=error_code,
            )
        )

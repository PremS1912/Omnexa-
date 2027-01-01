"""Track B fault-fix regressions (unit level, no database required).

Covers: workflow step validation/budgets, agent cost/schema ceilings,
rate-limit normalization/tiers/eviction, security headers on error
responses, files extraction/quota/integrity, RAG NaN/auto embeddings,
finetuning signed-eval gate, tool truncation, container sandbox
honest error, sandbox bootstrap smoke, dead-module wiring.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import uuid
import zipfile
import zlib
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from omnexa.core.config import Settings
from omnexa.domains.agents.schemas import AgentDefinitionCreate, AgentDefinitionUpdate
from omnexa.domains.agents.service import AgentsService, RunLimits
from omnexa.domains.files.exceptions import StorageError, StorageQuotaExceeded
from omnexa.domains.files.extraction import extract_text
from omnexa.domains.files.service import FilesService
from omnexa.domains.finetuning.schemas import EvalRunCreate
from omnexa.domains.finetuning.service import FineTuningService
from omnexa.domains.models import Capability, RegistryService
from omnexa.domains.models.schemas import ModelResponse, ProviderResponse
from omnexa.domains.rag.embeddings import build_embedding_provider, cosine_similarity
from omnexa.domains.sandbox import bootstrap
from omnexa.domains.sandbox.exceptions import SandboxError
from omnexa.domains.sandbox.protocol import ContainerSandboxRuntime
from omnexa.domains.tools.service import ToolsService
from omnexa.domains.workflows.engine import _bound_payload
from omnexa.domains.workflows.schemas import (
    WorkflowDefinitionCreate,
    validate_workflow_steps,
)
from omnexa.middleware.correlation import SecurityHeadersMiddleware
from omnexa.middleware.rate_limit import (
    RateLimitMiddleware,
    normalize_path,
    tier_for_path,
)


class TestWorkflowValidation:
    def test_unknown_operator_and_branch_rejected(self) -> None:
        with pytest.raises(ValidationError):
            WorkflowDefinitionCreate(
                name="x",
                steps=[{"id": "a", "type": "condition", "config": {"operator": "bogus"}}],
            )
        with pytest.raises(ValueError, match="branch target"):
            validate_workflow_steps(
                [
                    {
                        "id": "a",
                        "type": "condition",
                        "config": {"operator": "truthy", "on_true_step_id": "missing"},
                    }
                ]
            )

    def test_step_count_and_duplicate_ids_bounded(self) -> None:
        with pytest.raises(ValueError, match="at most"):
            validate_workflow_steps(
                [{"id": f"s{i}", "type": "action", "config": {}} for i in range(101)]
            )
        with pytest.raises(ValueError, match="Duplicate"):
            validate_workflow_steps(
                [
                    {"id": "a", "type": "action", "config": {}},
                    {"id": "a", "type": "action", "config": {}},
                ]
            )

    def test_oversized_output_bounded_not_crashing(self) -> None:
        bounded = _bound_payload({"x": "y" * 200_000})
        assert bounded["truncated"] is True
        assert bounded["original_bytes"] > 200_000


class TestAgentBudgets:
    def test_schema_ceilings(self) -> None:
        with pytest.raises(ValidationError):
            AgentDefinitionCreate(name="x", max_tokens=10**9)
        with pytest.raises(ValidationError):
            AgentDefinitionUpdate(max_cost=10**9)
        with pytest.raises(ValidationError):
            AgentDefinitionCreate(name="x", allowed_tools=["t"] * 101)

    def test_max_cost_zero_is_unlimited(self) -> None:
        service = AgentsService.__new__(AgentsService)
        run = SimpleNamespace(current_step=0, tokens_used=0, tool_calls_made=0, cost_estimate=999.0)
        definition = SimpleNamespace(max_steps=10, max_tokens=1000, max_tool_calls=5, max_cost=0)
        budget = service._check_budgets(run, definition, RunLimits.from_definition(definition))  # type: ignore[arg-type]
        assert budget["exhausted"] is False
        definition.max_cost = 10.0
        budget = service._check_budgets(run, definition, RunLimits.from_definition(definition))  # type: ignore[arg-type]
        assert "max_cost" in budget["reasons"]


class TestRateLimit:
    def test_normalize_path_collapses_ids(self) -> None:
        uid = str(uuid.uuid4())
        assert normalize_path(f"/api/v1/agents/runs/{uid}/resume") == (
            "/api/v1/agents/runs/{id}/resume"
        )
        assert normalize_path("/api/v1/files/123456/download") == "/api/v1/files/{id}/download"

    def test_tiers_stricter_for_login_ai_upload(self) -> None:
        assert tier_for_path("/api/v1/auth/login", 100)[1] < 100
        assert tier_for_path("/api/v1/agents", 100)[1] < 100
        assert tier_for_path("/api/v1/files", 100)[1] < 100
        assert tier_for_path("/api/v1/organizations", 100) == ("general", 100)

    @pytest.mark.asyncio
    async def test_429_and_security_headers(self) -> None:
        app = FastAPI()

        @app.get("/api/v1/auth/login")
        async def login() -> dict[str, bool]:
            return {"ok": True}

        app.add_middleware(RateLimitMiddleware, max_requests=100, window_seconds=60)
        app.add_middleware(SecurityHeadersMiddleware)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            last = None
            for _ in range(25):
                last = await client.get("/api/v1/auth/login")
            assert last is not None
            assert last.status_code == 429
            assert last.headers["strict-transport-security"].startswith("max-age=")
            assert "default-src 'none'" in last.headers["content-security-policy"]
            assert last.headers.get("retry-after")


class TestFilesExtraction:
    def test_docx_stdlib_and_zip_bomb_guard(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                'wordprocessingml/2006/main"><w:body><w:p><w:r>'
                "<w:t>Hello DOCX</w:t></w:r></w:p></w:body></w:document>",
            )
        assert extract_text("docx", buf.getvalue()).text == "Hello DOCX"

        bomb = io.BytesIO()
        with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", "x" * 5_000_000)
        with pytest.raises(Exception, match="compression ratio"):
            extract_text("docx", bomb.getvalue())

    def test_pdf_stdlib(self) -> None:
        stream = zlib.compress(b"BT (Hello PDF) Tj ET")
        pdf = (
            b"%PDF-1.4\n1 0 obj<</Filter/FlateDecode>>stream\n"
            + stream
            + b"\nendstream endobj %%EOF"
        )
        assert "Hello PDF" in extract_text("pdf", pdf).text

    def test_deep_json_no_recursion_error(self) -> None:
        deep = ('{"a":' * 150 + "1" + "}" * 150).encode()
        with pytest.raises(Exception, match="too deeply|not valid JSON"):
            extract_text("json", deep)


class _FakeRepo:
    def __init__(self, used: int = 0, record: Any = None) -> None:
        self.used = used
        self.record = record

    async def org_total_bytes(self, organization_id: uuid.UUID) -> int:
        return self.used

    async def get(self, organization_id: uuid.UUID, file_id: uuid.UUID) -> Any:
        return self.record


class _FakeStorage:
    backend_name = "local"

    def __init__(self, data: bytes = b"hello world") -> None:
        self.data = data
        self.put_key: str | None = None

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        self.put_key = key

    async def get(self, key: str) -> bytes:
        return self.data

    async def delete(self, key: str) -> None:
        return None


def _files_service(repo: _FakeRepo, storage: _FakeStorage, **settings: Any) -> FilesService:
    return FilesService(
        session=SimpleNamespace(),  # type: ignore[arg-type]
        repo=repo,  # type: ignore[arg-type]
        storage=storage,  # type: ignore[arg-type]
        settings=Settings(**settings),  # type: ignore[arg-type]
    )


class TestFilesService:
    @pytest.mark.asyncio
    async def test_space_filename_storage_key(self) -> None:
        storage = _FakeStorage()
        service = _files_service(_FakeRepo(), storage)
        # upload commits via session; stub the session calls.
        service.session = SimpleNamespace(  # type: ignore[assignment]
            commit=lambda: _async_none(), rollback=lambda: _async_none()
        )
        service.repo.add = lambda record: _async_value(record)  # type: ignore[attr-defined]
        record = await service.upload(
            uuid.uuid4(),
            filename="my report final.txt",
            declared_content_type="text/plain",
            data=b"hello world",
        )
        assert record.filename == "my report final.txt"
        assert storage.put_key is not None and " " not in storage.put_key

    @pytest.mark.asyncio
    async def test_org_quota_enforced(self) -> None:
        service = _files_service(_FakeRepo(used=1000), _FakeStorage(), FILES_ORG_QUOTA_BYTES=1000)
        with pytest.raises(StorageQuotaExceeded):
            await service.upload(
                uuid.uuid4(),
                filename="a.txt",
                declared_content_type="text/plain",
                data=b"hello",
            )

    @pytest.mark.asyncio
    async def test_download_sha_and_backend_guard(self) -> None:
        record = SimpleNamespace(
            id=uuid.uuid4(),
            storage_backend="s3",
            storage_key="k",
            sha256=hashlib.sha256(b"hello world").hexdigest(),
        )
        service = _files_service(_FakeRepo(record=record), _FakeStorage())
        with pytest.raises(StorageError, match="backend"):
            await service.download(uuid.uuid4(), record.id)
        record.storage_backend = "local"
        record.sha256 = "0" * 64
        with pytest.raises(StorageError, match="SHA-256"):
            await service.download(uuid.uuid4(), record.id)


async def _async_none() -> None:
    return None


async def _async_value(value: Any) -> Any:
    return value


class TestRag:
    def test_nan_cosine_is_zero(self) -> None:
        assert cosine_similarity([float("nan")], [1.0]) == 0.0

    def test_auto_embeddings_dev_and_prod(self) -> None:
        # Auto with no semantic model: labelled lexical fallback in
        # every environment (no longer a production failure).
        dev = build_embedding_provider(Settings())  # type: ignore[call-arg]
        assert dev.model_name == "lexical-hash-v1"
        assert dev.mode == "lexical"
        prod = Settings(  # type: ignore[call-arg]
            APP_ENV="production",
            INTEGRATION_ENCRYPTION_KEY="x" * 40,
        )
        prod_provider = build_embedding_provider(prod)
        assert prod_provider.model_name == "lexical-hash-v1"
        assert prod_provider.is_dev_fallback is False


class TestFinetuningGate:
    def test_signed_eval_verification(self) -> None:
        settings = Settings(FINETUNING_EVAL_SIGNING_KEY="executor-secret")  # type: ignore[call-arg]
        service = FineTuningService.__new__(FineTuningService)
        service.settings = settings
        suite_id = uuid.uuid4()
        outputs = {"case-1": "answer"}
        canonical = json.dumps(
            {"suite_id": str(suite_id), "candidate_model_id": None, "outputs": outputs},
            sort_keys=True,
            separators=(",", ":"),
        )
        signature = hmac.new(b"executor-secret", canonical.encode(), hashlib.sha256).hexdigest()
        signed = EvalRunCreate(label="x", outputs=outputs, executor_signature=signature)
        assert service._eval_signature_valid(suite_id, signed) is True
        unsigned = EvalRunCreate(label="x", outputs=outputs)
        assert service._eval_signature_valid(suite_id, unsigned) is False
        forged = EvalRunCreate(label="x", outputs=outputs, executor_signature="0" * 64)
        assert service._eval_signature_valid(suite_id, forged) is False


class TestDeadAndLow:
    def test_tool_truncation_envelope(self) -> None:
        service = ToolsService.__new__(ToolsService)
        truncated, flag = service._truncate({"x": "y" * 2_000_000})
        assert flag is True
        assert truncated["truncated"] is True

    @pytest.mark.asyncio
    async def test_container_runtime_honest_error(self) -> None:
        runtime = ContainerSandboxRuntime(docker_binary="")
        with pytest.raises(SandboxError) as excinfo:
            await runtime.create_session("org")
        assert excinfo.value.status_code == 503
        assert "Docker" in excinfo.value.message

    def test_sandbox_bootstrap_smoke(self) -> None:
        assert bootstrap.main([]) != 0
        mechanisms = bootstrap._mechanisms()
        assert mechanisms  # structure exists and is importable

    def test_dead_modules_wired(self) -> None:
        assert Capability.validate("tools") is True
        assert Capability.validate("bogus") is False
        assert RegistryService is not None

    def test_legacy_double_encoded_json_parsed(self) -> None:
        provider = ProviderResponse.model_validate(
            {
                "id": uuid.uuid4(),
                "name": "p",
                "display_name": "P",
                "is_active": True,
                "metadata_json": '{"a": 1}',
                "created_at": "2026-01-01T00:00:00",
                "updated_at": "2026-01-01T00:00:00",
            }
        )
        assert provider.metadata == {"a": 1}
        model = ModelResponse.model_validate(
            {
                "id": uuid.uuid4(),
                "provider_id": uuid.uuid4(),
                "canonical_id": "p/m",
                "display_name": "M",
                "is_active": True,
                "supports_chat": True,
                "supports_streaming": False,
                "supports_tools": False,
                "supports_vision": False,
                "supports_reasoning": False,
                "capabilities_json": '{"tools": true}',
                "input_modalities": '["text"]',
                "created_at": "2026-01-01T00:00:00",
                "updated_at": "2026-01-01T00:00:00",
            }
        )
        assert model.capabilities == {"tools": True}
        assert model.input_modalities == ["text"]

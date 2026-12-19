"""Fine-tuning service (Phase 27): datasets, eval, adapters, training jobs.

Interfaces and gates only. No training execution exists in this slice:
starting an approved job checks configuration/hardware and lands in
``blocked_hardware`` (or stays ``queued`` awaiting a future executor) —
it never reports a fake training success (ADR-0023).
"""

import hashlib
import hmac
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import Settings
from omnexa.core.logging import get_logger
from omnexa.domains.admin.models import AdminAuditLogModel
from omnexa.domains.auth.roles import require_org_admin
from omnexa.domains.finetuning.exceptions import (
    DuplicateExample,
    FineTuningNotFound,
    FineTuningValidationFailed,
    InvalidStateTransition,
    PromotionGateFailed,
)
from omnexa.domains.finetuning.logic import (
    assign_splits,
    comparison_verdict,
    content_hash,
    normalize_example,
    score_output,
    validate_consent,
    validate_scoring,
)
from omnexa.domains.finetuning.models import (
    EvalCase,
    EvalComparison,
    EvalRun,
    EvalSuite,
    ModelAdapter,
    TrainingDataset,
    TrainingExample,
    TrainingJob,
)
from omnexa.domains.finetuning.repository import FineTuningRepository
from omnexa.domains.finetuning.schemas import (
    AdapterCreate,
    ApprovalRequest,
    DatasetCreate,
    DatasetExportRequest,
    DatasetExportResponse,
    EvalCaseCreate,
    EvalRunCreate,
    EvalSuiteCreate,
    ExampleCreate,
    TrainingJobCreate,
)
from omnexa.domains.models.models import Model

logger = get_logger(__name__)

TRAINING_METHODS = ("lora", "qlora", "full")
CANCELLABLE_JOB_STATUSES = (
    "draft",
    "pending_approval",
    "approved",
    "queued",
    "blocked_hardware",
    "blocked_no_executor",
)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class FineTuningService:
    def __init__(
        self,
        session: AsyncSession,
        repo: FineTuningRepository,
        settings: Settings,
        actor_user_id: UUID | None = None,
    ) -> None:
        self.session = session
        self.repo = repo
        self.settings = settings
        self.actor_user_id = actor_user_id

    async def _audit(
        self, org_id: UUID, action: str, target_type: str, target_id: UUID, details: dict[str, Any]
    ) -> None:
        self.session.add(
            AdminAuditLogModel(
                organization_id=org_id,
                actor_user_id=self.actor_user_id,
                action=action,
                target_type=target_type,
                target_id=str(target_id),
                details=details,
            )
        )
        logger.info(action, organization_id=str(org_id), target_id=str(target_id), **details)

    async def _require_base_model(self, canonical_id: str) -> None:
        result = await self.session.execute(select(Model).where(Model.canonical_id == canonical_id))
        if result.scalar_one_or_none() is None:
            raise FineTuningValidationFailed(
                message=f"Base model canonical id is not registered: {canonical_id}"
            )

    # -- Datasets ---------------------------------------------------------
    async def create_dataset(self, org_id: UUID, data: DatasetCreate) -> TrainingDataset:
        validate_consent(
            data.source_type,
            data.consent_approved,
            data.consent_reference,
            data.separate_consent_approved,
        )
        dataset = TrainingDataset(
            organization_id=org_id,
            created_by_user_id=self.actor_user_id,
            name=data.name,
            version=data.version,
            description=data.description,
            source_type=data.source_type,
            consent_approved=data.consent_approved,
            consent_reference=(data.consent_reference or "").strip(),
            separate_consent_approved=data.separate_consent_approved,
            status="draft",
        )
        await self.repo.add(dataset)
        await self._audit(
            org_id,
            "finetuning.dataset_created",
            "training_dataset",
            dataset.id,
            {"source_type": data.source_type},
        )
        return dataset

    async def get_dataset(self, org_id: UUID, dataset_id: UUID) -> TrainingDataset:
        dataset = await self.repo.get_dataset(org_id, dataset_id)
        if dataset is None:
            raise FineTuningNotFound(message="Dataset not found.")
        return dataset

    async def list_datasets(self, org_id: UUID, limit: int = 50) -> list[TrainingDataset]:
        return await self.repo.list_datasets(org_id, limit)

    async def add_examples(
        self, org_id: UUID, dataset_id: UUID, examples: list[ExampleCreate]
    ) -> list[TrainingExample]:
        await self.get_dataset(org_id, dataset_id)
        existing = {e.content_hash for e in await self.repo.list_examples(org_id, dataset_id)}
        created: list[TrainingExample] = []
        for item in examples:
            payload, warnings = normalize_example(item.instruction, item.response, item.messages)
            digest = content_hash(payload)
            if digest in existing:
                raise DuplicateExample()
            existing.add(digest)
            example = TrainingExample(
                organization_id=org_id,
                dataset_id=dataset_id,
                payload=payload,
                content_hash=digest,
                warnings=warnings,
            )
            await self.repo.add(example)
            created.append(example)
        await self._audit(
            org_id,
            "finetuning.examples_added",
            "training_dataset",
            dataset_id,
            {"count": len(created)},
        )
        return created

    async def list_examples(self, org_id: UUID, dataset_id: UUID) -> list[TrainingExample]:
        await self.get_dataset(org_id, dataset_id)
        return await self.repo.list_examples(org_id, dataset_id)

    async def export_dataset(
        self, org_id: UUID, dataset_id: UUID, request: DatasetExportRequest
    ) -> DatasetExportResponse:
        await self.get_dataset(org_id, dataset_id)
        examples = await self.repo.list_examples(org_id, dataset_id)
        if not examples:
            raise FineTuningValidationFailed(message="Cannot export an empty dataset.")
        splits = assign_splits([e.content_hash for e in examples], request.validation_ratio)
        lines: list[str] = []
        warnings: set[str] = set()
        for example in examples:  # ordered by content_hash: deterministic
            warnings.update(example.warnings)
            record = {**example.payload, "split": splits[example.content_hash]}
            lines.append(json.dumps(record, sort_keys=True, ensure_ascii=False))
        content = "\n".join(lines) + "\n"
        train_count = sum(1 for s in splits.values() if s == "train")
        export = DatasetExportResponse(
            dataset_id=dataset_id,
            example_count=len(examples),
            train_count=train_count,
            validation_count=len(examples) - train_count,
            checksum_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            warnings=sorted(warnings),
            content=content,
        )
        await self._audit(
            org_id,
            "finetuning.dataset_exported",
            "training_dataset",
            dataset_id,
            {"example_count": len(examples), "checksum_sha256": export.checksum_sha256},
        )
        return export

    # -- Eval harness -----------------------------------------------------
    async def create_suite(self, org_id: UUID, data: EvalSuiteCreate) -> EvalSuite:
        suite = EvalSuite(
            organization_id=org_id,
            created_by_user_id=self.actor_user_id,
            name=data.name,
            description=data.description,
        )
        await self.repo.add(suite)
        for case in data.cases:
            await self._add_case(org_id, suite.id, case)
        await self._audit(
            org_id,
            "finetuning.eval_suite_created",
            "eval_suite",
            suite.id,
            {"case_count": len(data.cases)},
        )
        return suite

    async def _add_case(self, org_id: UUID, suite_id: UUID, data: EvalCaseCreate) -> EvalCase:
        if not data.prompt.strip():
            raise FineTuningValidationFailed(message="Eval case prompt must not be empty.")
        validate_scoring(data.scoring_type, data.expected)
        case = EvalCase(
            organization_id=org_id,
            suite_id=suite_id,
            prompt=data.prompt,
            expected=data.expected,
            scoring_type=data.scoring_type,
        )
        return await self.repo.add(case)

    async def get_suite(self, org_id: UUID, suite_id: UUID) -> EvalSuite:
        suite = await self.repo.get_suite(org_id, suite_id)
        if suite is None:
            raise FineTuningNotFound(message="Eval suite not found.")
        return suite

    async def list_suites(self, org_id: UUID, limit: int = 50) -> list[EvalSuite]:
        return await self.repo.list_suites(org_id, limit)

    async def add_case(self, org_id: UUID, suite_id: UUID, data: EvalCaseCreate) -> EvalCase:
        await self.get_suite(org_id, suite_id)
        return await self._add_case(org_id, suite_id, data)

    async def list_cases(self, org_id: UUID, suite_id: UUID) -> list[EvalCase]:
        await self.get_suite(org_id, suite_id)
        return await self.repo.list_cases(org_id, suite_id)

    def _eval_signature_valid(self, suite_id: UUID, data: EvalRunCreate) -> bool:
        """Verify an executor HMAC over the canonical eval payload.

        Only a holder of FINETUNING_EVAL_SIGNING_KEY (the eval executor,
        not an API user) can produce a verified run. No key configured
        means no signature can ever validate.
        """
        key = getattr(self.settings, "finetuning_eval_signing_key", "") or ""
        if not key or not data.executor_signature:
            return False
        canonical = json.dumps(
            {
                "suite_id": str(suite_id),
                "candidate_model_id": data.candidate_model_id,
                "outputs": data.outputs,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        expected = hmac.new(key.encode(), canonical.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, data.executor_signature.strip().lower())

    async def create_run(self, org_id: UUID, suite_id: UUID, data: EvalRunCreate) -> EvalRun:
        await self.get_suite(org_id, suite_id)
        cases = await self.repo.list_cases(org_id, suite_id)
        if not cases:
            raise FineTuningValidationFailed(message="Cannot run an eval suite with no cases.")
        results: list[dict[str, Any]] = []
        passed = 0
        for case in cases:
            output = data.outputs.get(str(case.id))
            ok = score_output(case.scoring_type, case.expected, output)
            passed += int(ok)
            results.append(
                {
                    "case_id": str(case.id),
                    "scoring_type": case.scoring_type,
                    "passed": ok,
                    "output": output,
                }
            )
        verified = self._eval_signature_valid(suite_id, data)
        if data.executor_signature and not verified:
            raise FineTuningValidationFailed(message="Eval executor signature is invalid.")
        run = EvalRun(
            organization_id=org_id,
            suite_id=suite_id,
            created_by_user_id=self.actor_user_id,
            label=data.label,
            candidate_model_id=data.candidate_model_id,
            # User-supplied outputs are unverified by construction; only
            # executor-signed results count as completed for promotion.
            status="completed" if verified else "completed_unverified",
            total_cases=len(cases),
            passed_cases=passed,
            pass_rate=passed / len(cases),
            results=results,
        )
        await self.repo.add(run)
        await self._audit(
            org_id,
            "finetuning.eval_run_completed",
            "eval_run",
            run.id,
            {"pass_rate": run.pass_rate, "total_cases": len(cases)},
        )
        return run

    async def get_run(self, org_id: UUID, run_id: UUID) -> EvalRun:
        run = await self.repo.get_run(org_id, run_id)
        if run is None:
            raise FineTuningNotFound(message="Eval run not found.")
        return run

    async def list_runs(self, org_id: UUID, suite_id: UUID) -> list[EvalRun]:
        await self.get_suite(org_id, suite_id)
        return await self.repo.list_runs(org_id, suite_id)

    async def compare_runs(
        self, org_id: UUID, candidate_run_id: UUID, baseline_run_id: UUID
    ) -> EvalComparison:
        candidate = await self.get_run(org_id, candidate_run_id)
        baseline = await self.get_run(org_id, baseline_run_id)
        if candidate.suite_id != baseline.suite_id:
            raise FineTuningValidationFailed(
                message="Baseline and candidate runs must belong to the same eval suite."
            )
        if candidate.id == baseline.id:
            raise FineTuningValidationFailed(message="A run cannot be compared with itself.")
        comparison = EvalComparison(
            organization_id=org_id,
            suite_id=candidate.suite_id,
            baseline_run_id=baseline.id,
            candidate_run_id=candidate.id,
            baseline_pass_rate=baseline.pass_rate,
            candidate_pass_rate=candidate.pass_rate,
            delta=candidate.pass_rate - baseline.pass_rate,
            verdict=comparison_verdict(baseline.pass_rate, candidate.pass_rate),
        )
        await self.repo.add(comparison)
        await self._audit(
            org_id,
            "finetuning.eval_compared",
            "eval_comparison",
            comparison.id,
            {"verdict": comparison.verdict, "delta": comparison.delta},
        )
        return comparison

    # -- Adapter registry -------------------------------------------------
    async def create_adapter(self, org_id: UUID, data: AdapterCreate) -> ModelAdapter:
        await self._require_base_model(data.base_model_canonical_id)
        if data.dataset_id is not None:
            await self.get_dataset(org_id, data.dataset_id)
        if data.eval_run_id is not None:
            await self.get_run(org_id, data.eval_run_id)
        if data.eval_comparison_id is not None:
            await self._get_comparison(org_id, data.eval_comparison_id)
        adapter = ModelAdapter(
            organization_id=org_id,
            created_by_user_id=self.actor_user_id,
            name=data.name,
            version=data.version,
            base_model_canonical_id=data.base_model_canonical_id,
            dataset_id=data.dataset_id,
            eval_run_id=data.eval_run_id,
            eval_comparison_id=data.eval_comparison_id,
            artifact_reference=data.artifact_reference,
            status="candidate",
        )
        await self.repo.add(adapter)
        await self._audit(
            org_id,
            "finetuning.adapter_registered",
            "model_adapter",
            adapter.id,
            {"base_model_canonical_id": data.base_model_canonical_id},
        )
        return adapter

    async def _get_comparison(self, org_id: UUID, comparison_id: UUID) -> EvalComparison:
        comparison = await self.repo.get_comparison(org_id, comparison_id)
        if comparison is None:
            raise FineTuningNotFound(message="Eval comparison not found.")
        return comparison

    async def get_adapter(self, org_id: UUID, adapter_id: UUID) -> ModelAdapter:
        adapter = await self.repo.get_adapter(org_id, adapter_id)
        if adapter is None:
            raise FineTuningNotFound(message="Adapter not found.")
        return adapter

    async def list_adapters(self, org_id: UUID, limit: int = 50) -> list[ModelAdapter]:
        return await self.repo.list_adapters(org_id, limit)

    async def decide_adapter(
        self, org_id: UUID, adapter_id: UUID, *, approve: bool, request: ApprovalRequest
    ) -> ModelAdapter:
        adapter = await self.get_adapter(org_id, adapter_id)
        await require_org_admin(
            self.session, org_id, self.actor_user_id, requester_id=adapter.created_by_user_id
        )
        if adapter.status != "candidate":
            raise InvalidStateTransition(
                message=f"Adapter in status {adapter.status} cannot be approved or rejected."
            )
        if approve and (not request.approved or not (request.approval_reference or "").strip()):
            raise PromotionGateFailed(
                message="Adapter approval requires approved=true and an approval_reference."
            )
        adapter.status = "approved" if approve else "rejected"
        adapter.updated_at = _utcnow()
        if approve:
            adapter.approved_by_user_id = self.actor_user_id
            adapter.approval_reference = (request.approval_reference or "").strip()
        await self.repo.flush()
        await self._audit(
            org_id, f"finetuning.adapter_{adapter.status}", "model_adapter", adapter.id, {}
        )
        return adapter

    async def promote_adapter(
        self, org_id: UUID, adapter_id: UUID, request: ApprovalRequest
    ) -> ModelAdapter:
        adapter = await self.get_adapter(org_id, adapter_id)
        await require_org_admin(
            self.session, org_id, self.actor_user_id, requester_id=adapter.created_by_user_id
        )
        if adapter.status != "approved":
            raise InvalidStateTransition(
                message=(
                    f"Adapter in status {adapter.status} cannot be promoted; "
                    "it must be approved first (promotion does not bypass approval)."
                )
            )
        if not request.approved or not (request.approval_reference or "").strip():
            raise PromotionGateFailed(
                message="Promotion requires explicit approval (approved=true and approval_reference)."
            )
        comparison_id = request.eval_comparison_id or adapter.eval_comparison_id
        if comparison_id is None:
            raise PromotionGateFailed(
                message="Promotion requires a passing eval comparison against the baseline."
            )
        comparison = await self._get_comparison(org_id, comparison_id)
        candidate_run = await self.get_run(org_id, comparison.candidate_run_id)
        baseline_run = await self.get_run(org_id, comparison.baseline_run_id)
        if candidate_run.status != "completed" or baseline_run.status != "completed":
            raise PromotionGateFailed(
                message=(
                    "Promotion blocked: eval runs are unverified "
                    "(user-supplied outputs). Only executor-produced or "
                    "executor-signed eval results can support promotion."
                )
            )
        if comparison.verdict != "win":
            raise PromotionGateFailed(
                message=(
                    "Promotion blocked: candidate did not beat the baseline "
                    f"(verdict={comparison.verdict}, delta={comparison.delta})."
                )
            )
        adapter.eval_comparison_id = comparison.id
        adapter.eval_run_id = adapter.eval_run_id or comparison.candidate_run_id
        adapter.status = "promoted"
        adapter.approved_by_user_id = self.actor_user_id
        adapter.approval_reference = (request.approval_reference or "").strip()
        adapter.promoted_at = _utcnow()
        adapter.updated_at = _utcnow()
        await self.repo.flush()
        await self._audit(
            org_id,
            "finetuning.adapter_promoted",
            "model_adapter",
            adapter.id,
            {"eval_comparison_id": str(comparison.id)},
        )
        return adapter

    # -- Training jobs ----------------------------------------------------
    async def create_job(self, org_id: UUID, data: TrainingJobCreate) -> TrainingJob:
        if data.method not in TRAINING_METHODS:
            raise FineTuningValidationFailed(
                message=f"method must be one of {', '.join(TRAINING_METHODS)}."
            )
        await self.get_dataset(org_id, data.dataset_id)
        await self._require_base_model(data.base_model_canonical_id)
        if data.adapter_id is not None:
            await self.get_adapter(org_id, data.adapter_id)
        job = TrainingJob(
            organization_id=org_id,
            created_by_user_id=self.actor_user_id,
            name=data.name,
            dataset_id=data.dataset_id,
            base_model_canonical_id=data.base_model_canonical_id,
            adapter_id=data.adapter_id,
            method=data.method,
            required_vram_gb=data.required_vram_gb,
            hyperparameters=data.hyperparameters,
            status="draft",
        )
        await self.repo.add(job)
        await self._audit(
            org_id,
            "finetuning.training_job_created",
            "training_job",
            job.id,
            {"method": data.method, "required_vram_gb": data.required_vram_gb},
        )
        return job

    async def get_job(self, org_id: UUID, job_id: UUID) -> TrainingJob:
        job = await self.repo.get_job(org_id, job_id)
        if job is None:
            raise FineTuningNotFound(message="Training job not found.")
        return job

    async def list_jobs(self, org_id: UUID, limit: int = 50) -> list[TrainingJob]:
        return await self.repo.list_jobs(org_id, limit)

    async def _transition(
        self, org_id: UUID, job: TrainingJob, status: str, reason: str | None = None
    ) -> TrainingJob:
        job.status = status
        job.status_reason = reason
        job.updated_at = _utcnow()
        await self.repo.flush()
        await self._audit(
            org_id, f"finetuning.training_job_{status}", "training_job", job.id, {"reason": reason}
        )
        return job

    async def submit_job(self, org_id: UUID, job_id: UUID) -> TrainingJob:
        job = await self.get_job(org_id, job_id)
        if job.status != "draft":
            raise InvalidStateTransition(message=f"Job in status {job.status} cannot be submitted.")
        return await self._transition(org_id, job, "pending_approval")

    async def approve_job(
        self, org_id: UUID, job_id: UUID, request: ApprovalRequest
    ) -> TrainingJob:
        job = await self.get_job(org_id, job_id)
        await require_org_admin(
            self.session, org_id, self.actor_user_id, requester_id=job.created_by_user_id
        )
        if job.status != "pending_approval":
            raise InvalidStateTransition(
                message=f"Job in status {job.status} cannot be approved; submit it first."
            )
        if not request.approved or not (request.approval_reference or "").strip():
            raise PromotionGateFailed(
                message="Training approval requires approved=true and an approval_reference."
            )
        job.approved_by_user_id = self.actor_user_id
        job.approval_reference = (request.approval_reference or "").strip()
        return await self._transition(org_id, job, "approved")

    async def start_job(self, org_id: UUID, job_id: UUID) -> TrainingJob:
        """Queue an approved job, then apply the hardware/config gate honestly."""
        job = await self.get_job(org_id, job_id)
        if job.status not in ("approved", "blocked_hardware", "blocked_no_executor"):
            raise InvalidStateTransition(
                message=f"Job in status {job.status} cannot be started; approval is required first."
            )
        await self._transition(org_id, job, "queued")
        if not self.settings.training_enabled:
            return await self._transition(
                org_id,
                job,
                "blocked_hardware",
                "Training is disabled (TRAINING_ENABLED=false). No training was run. "
                "Enable it only on target GPU hardware with owner approval.",
            )
        available = self.settings.training_available_vram_gb
        if job.required_vram_gb > available:
            return await self._transition(
                org_id,
                job,
                "blocked_hardware",
                f"Insufficient VRAM: job requires {job.required_vram_gb} GB, "
                f"configured available is {available} GB. No training was run.",
            )
        # Config/hardware gate passed, but this slice ships no executor:
        # land in an explicit blocked state rather than queueing forever
        # or fabricating a run. Restart is allowed from blocked states.
        return await self._transition(
            org_id,
            job,
            "blocked_no_executor",
            "Hardware/config gate passed; no training executor is provisioned "
            "in the P27 interface slice, so no training was run.",
        )

    async def cancel_job(self, org_id: UUID, job_id: UUID) -> TrainingJob:
        job = await self.get_job(org_id, job_id)
        if job.status not in CANCELLABLE_JOB_STATUSES:
            raise InvalidStateTransition(message=f"Job in status {job.status} cannot be cancelled.")
        return await self._transition(org_id, job, "cancelled")

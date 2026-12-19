"""Fine-tuning domain models (Phase 27).

Interfaces only: datasets, eval harness, adapter registry metadata and
training-job records. No weights, checkpoints or training execution live
here — actual training is blocked pending target GPU hardware (ADR-0023).
Every table is tenant-scoped at the query layer (ADR-0004).
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from omnexa.core.uuid7 import uuid7
from omnexa.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _org_fk() -> Mapped[UUID]:
    return mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class TrainingDataset(Base):
    __tablename__ = "training_datasets"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "name", "version", name="uq_training_datasets_org_name_version"
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = _org_fk()
    created_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(50), nullable=False, server_default="1")
    description: Mapped[str | None] = mapped_column(Text(), nullable=True)
    # synthetic | manual | licensed | production | memory
    source_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    consent_approved: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, server_default="false"
    )
    consent_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    separate_consent_approved: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, server_default="false"
    )
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="draft", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class TrainingExample(Base):
    __tablename__ = "training_examples"
    __table_args__ = (
        UniqueConstraint("dataset_id", "content_hash", name="uq_training_examples_dataset_hash"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = _org_fk()
    dataset_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("training_datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB(), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    warnings: Mapped[list[str]] = mapped_column(JSONB(), nullable=False, server_default="'[]'")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class EvalSuite(Base):
    __tablename__ = "eval_suites"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = _org_fk()
    created_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class EvalCase(Base):
    __tablename__ = "eval_cases"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = _org_fk()
    suite_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("eval_suites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    prompt: Mapped[str] = mapped_column(Text(), nullable=False)
    expected: Mapped[str] = mapped_column(Text(), nullable=False)
    # exact | contains | regex
    scoring_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default="exact")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = _org_fk()
    suite_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("eval_suites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    candidate_model_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="completed", index=True
    )
    total_cases: Mapped[int] = mapped_column(Integer(), nullable=False, server_default="0")
    passed_cases: Mapped[int] = mapped_column(Integer(), nullable=False, server_default="0")
    pass_rate: Mapped[float] = mapped_column(Float(), nullable=False, server_default="0")
    results: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB(), nullable=False, server_default="'[]'"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class EvalComparison(Base):
    __tablename__ = "eval_comparisons"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = _org_fk()
    suite_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("eval_suites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    baseline_run_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("eval_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_run_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("eval_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    baseline_pass_rate: Mapped[float] = mapped_column(Float(), nullable=False)
    candidate_pass_rate: Mapped[float] = mapped_column(Float(), nullable=False)
    delta: Mapped[float] = mapped_column(Float(), nullable=False)
    # win | loss | tie (candidate vs baseline)
    verdict: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class ModelAdapter(Base):
    __tablename__ = "model_adapters"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "name", "version", name="uq_model_adapters_org_name_version"
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = _org_fk()
    created_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(50), nullable=False, server_default="1")
    base_model_canonical_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    dataset_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("training_datasets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    eval_run_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("eval_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    eval_comparison_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("eval_comparisons.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # candidate | approved | rejected | promoted
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="candidate", index=True
    )
    artifact_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    approved_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    approval_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class TrainingJob(Base):
    __tablename__ = "training_jobs"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid7)
    organization_id: Mapped[UUID] = _org_fk()
    created_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    dataset_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("training_datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    base_model_canonical_id: Mapped[str] = mapped_column(String(255), nullable=False)
    adapter_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("model_adapters.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # lora | qlora | full
    method: Mapped[str] = mapped_column(String(20), nullable=False, server_default="qlora")
    required_vram_gb: Mapped[float] = mapped_column(Float(), nullable=False)
    hyperparameters: Mapped[dict[str, Any]] = mapped_column(
        JSONB(), nullable=False, server_default="'{}'"
    )
    # draft | pending_approval | approved | queued | blocked_hardware | cancelled | failed
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default="draft", index=True
    )
    status_reason: Mapped[str | None] = mapped_column(Text(), nullable=True)
    approved_by_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    approval_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

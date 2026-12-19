"""Add fine-tuning interface tables (Phase 27).

Datasets/examples, eval suites/cases/runs/comparisons, adapter registry
metadata and training-job records. No weights or training execution:
actual training is hardware-blocked (ADR-0023).

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-19
"""

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def _org() -> sa.Column[uuid.UUID]:
    return sa.Column(
        "organization_id",
        UUID(as_uuid=True),
        sa.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )


def _fk(
    name: str, target: str, *, nullable: bool = False, ondelete: str = "CASCADE"
) -> sa.Column[uuid.UUID]:
    return sa.Column(
        name, UUID(as_uuid=True), sa.ForeignKey(target, ondelete=ondelete), nullable=nullable
    )


def upgrade() -> None:
    op.create_table(
        "training_datasets",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _org(),
        sa.Column("created_by_user_id", UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False, server_default="1"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_type", sa.String(length=30), nullable=False),
        sa.Column("consent_approved", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("consent_reference", sa.String(length=500), nullable=False),
        sa.Column(
            "separate_consent_approved", sa.Boolean(), nullable=False, server_default="false"
        ),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "organization_id", "name", "version", name="uq_training_datasets_org_name_version"
        ),
    )
    op.create_index(
        "ix_training_datasets_organization_id", "training_datasets", ["organization_id"]
    )
    op.create_index("ix_training_datasets_name", "training_datasets", ["name"])
    op.create_index("ix_training_datasets_source_type", "training_datasets", ["source_type"])
    op.create_index("ix_training_datasets_status", "training_datasets", ["status"])

    op.create_table(
        "training_examples",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _org(),
        _fk("dataset_id", "training_datasets.id"),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("warnings", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("dataset_id", "content_hash", name="uq_training_examples_dataset_hash"),
    )
    op.create_index(
        "ix_training_examples_organization_id", "training_examples", ["organization_id"]
    )
    op.create_index("ix_training_examples_dataset_id", "training_examples", ["dataset_id"])
    op.create_index("ix_training_examples_content_hash", "training_examples", ["content_hash"])

    op.create_table(
        "eval_suites",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _org(),
        sa.Column("created_by_user_id", UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_eval_suites_organization_id", "eval_suites", ["organization_id"])
    op.create_index("ix_eval_suites_name", "eval_suites", ["name"])

    op.create_table(
        "eval_cases",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _org(),
        _fk("suite_id", "eval_suites.id"),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("expected", sa.Text(), nullable=False),
        sa.Column("scoring_type", sa.String(length=20), nullable=False, server_default="exact"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_eval_cases_organization_id", "eval_cases", ["organization_id"])
    op.create_index("ix_eval_cases_suite_id", "eval_cases", ["suite_id"])

    op.create_table(
        "eval_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _org(),
        _fk("suite_id", "eval_suites.id"),
        sa.Column("created_by_user_id", UUID(as_uuid=True), nullable=True),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("candidate_model_id", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="completed"),
        sa.Column("total_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("passed_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pass_rate", sa.Float(), nullable=False, server_default="0"),
        sa.Column("results", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_eval_runs_organization_id", "eval_runs", ["organization_id"])
    op.create_index("ix_eval_runs_suite_id", "eval_runs", ["suite_id"])
    op.create_index("ix_eval_runs_status", "eval_runs", ["status"])

    op.create_table(
        "eval_comparisons",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _org(),
        _fk("suite_id", "eval_suites.id"),
        _fk("baseline_run_id", "eval_runs.id"),
        _fk("candidate_run_id", "eval_runs.id"),
        sa.Column("baseline_pass_rate", sa.Float(), nullable=False),
        sa.Column("candidate_pass_rate", sa.Float(), nullable=False),
        sa.Column("delta", sa.Float(), nullable=False),
        sa.Column("verdict", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_eval_comparisons_organization_id", "eval_comparisons", ["organization_id"])
    op.create_index("ix_eval_comparisons_suite_id", "eval_comparisons", ["suite_id"])
    op.create_index("ix_eval_comparisons_baseline_run_id", "eval_comparisons", ["baseline_run_id"])
    op.create_index(
        "ix_eval_comparisons_candidate_run_id", "eval_comparisons", ["candidate_run_id"]
    )
    op.create_index("ix_eval_comparisons_verdict", "eval_comparisons", ["verdict"])

    op.create_table(
        "model_adapters",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _org(),
        sa.Column("created_by_user_id", UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False, server_default="1"),
        sa.Column("base_model_canonical_id", sa.String(length=255), nullable=False),
        _fk("dataset_id", "training_datasets.id", nullable=True, ondelete="SET NULL"),
        _fk("eval_run_id", "eval_runs.id", nullable=True, ondelete="SET NULL"),
        _fk("eval_comparison_id", "eval_comparisons.id", nullable=True, ondelete="SET NULL"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="candidate"),
        sa.Column("artifact_reference", sa.String(length=500), nullable=True),
        sa.Column("approved_by_user_id", UUID(as_uuid=True), nullable=True),
        sa.Column("approval_reference", sa.String(length=500), nullable=True),
        sa.Column("promoted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "organization_id", "name", "version", name="uq_model_adapters_org_name_version"
        ),
    )
    op.create_index("ix_model_adapters_organization_id", "model_adapters", ["organization_id"])
    op.create_index("ix_model_adapters_name", "model_adapters", ["name"])
    op.create_index(
        "ix_model_adapters_base_model_canonical_id", "model_adapters", ["base_model_canonical_id"]
    )
    op.create_index("ix_model_adapters_dataset_id", "model_adapters", ["dataset_id"])
    op.create_index("ix_model_adapters_eval_run_id", "model_adapters", ["eval_run_id"])
    op.create_index(
        "ix_model_adapters_eval_comparison_id", "model_adapters", ["eval_comparison_id"]
    )
    op.create_index("ix_model_adapters_status", "model_adapters", ["status"])

    op.create_table(
        "training_jobs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        _org(),
        sa.Column("created_by_user_id", UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        _fk("dataset_id", "training_datasets.id"),
        sa.Column("base_model_canonical_id", sa.String(length=255), nullable=False),
        _fk("adapter_id", "model_adapters.id", nullable=True, ondelete="SET NULL"),
        sa.Column("method", sa.String(length=20), nullable=False, server_default="qlora"),
        sa.Column("required_vram_gb", sa.Float(), nullable=False),
        sa.Column(
            "hyperparameters", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="draft"),
        sa.Column("status_reason", sa.Text(), nullable=True),
        sa.Column("approved_by_user_id", UUID(as_uuid=True), nullable=True),
        sa.Column("approval_reference", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_training_jobs_organization_id", "training_jobs", ["organization_id"])
    op.create_index("ix_training_jobs_name", "training_jobs", ["name"])
    op.create_index("ix_training_jobs_dataset_id", "training_jobs", ["dataset_id"])
    op.create_index("ix_training_jobs_adapter_id", "training_jobs", ["adapter_id"])
    op.create_index("ix_training_jobs_status", "training_jobs", ["status"])


def downgrade() -> None:
    op.drop_table("training_jobs")
    op.drop_table("model_adapters")
    op.drop_table("eval_comparisons")
    op.drop_table("eval_runs")
    op.drop_table("eval_cases")
    op.drop_table("eval_suites")
    op.drop_table("training_examples")
    op.drop_table("training_datasets")

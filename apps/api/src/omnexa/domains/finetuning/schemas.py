"""Fine-tuning domain schemas (Phase 27)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DatasetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    version: str = Field(default="1", min_length=1, max_length=50)
    description: str | None = None
    source_type: str = Field(min_length=1, max_length=30)
    consent_approved: bool = False
    consent_reference: str | None = Field(default=None, max_length=500)
    separate_consent_approved: bool = False


class DatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    created_by_user_id: UUID | None = None
    name: str
    version: str
    description: str | None = None
    source_type: str
    consent_approved: bool
    consent_reference: str
    separate_consent_approved: bool
    status: str
    example_count: int = 0
    created_at: datetime
    updated_at: datetime


class ExampleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str | None = None
    response: str | None = None
    messages: list[dict[str, str]] | None = None


class ExamplesCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    examples: list[ExampleCreate] = Field(min_length=1, max_length=500)


class ExampleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    dataset_id: UUID
    payload: dict[str, Any]
    content_hash: str
    warnings: list[str]
    created_at: datetime


class DatasetExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    validation_ratio: float = Field(default=0.1, ge=0.0, le=0.5)


class DatasetExportResponse(BaseModel):
    dataset_id: UUID
    format: str = "jsonl"
    example_count: int
    train_count: int
    validation_count: int
    checksum_sha256: str
    warnings: list[str]
    content: str


class EvalCaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=20000)
    expected: str = Field(min_length=1, max_length=20000)
    scoring_type: str = "exact"


class EvalSuiteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    cases: list[EvalCaseCreate] = Field(default_factory=list, max_length=500)


class EvalCaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    suite_id: UUID
    prompt: str
    expected: str
    scoring_type: str
    created_at: datetime


class EvalSuiteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    created_by_user_id: UUID | None = None
    name: str
    description: str | None = None
    case_count: int = 0
    created_at: datetime
    updated_at: datetime


class EvalRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=255)
    candidate_model_id: str | None = Field(default=None, max_length=255)
    # Supplied candidate outputs keyed by eval case id; no live model call.
    # Without a valid executor HMAC signature the run is recorded as
    # completed_unverified and cannot support adapter promotion.
    outputs: dict[str, str] = Field(default_factory=dict, max_length=500)
    executor_signature: str | None = Field(default=None, max_length=256)


class EvalRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    suite_id: UUID
    created_by_user_id: UUID | None = None
    label: str
    candidate_model_id: str | None = None
    status: str
    total_cases: int
    passed_cases: int
    pass_rate: float
    results: list[dict[str, Any]]
    created_at: datetime


class EvalCompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline_run_id: UUID


class EvalComparisonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    suite_id: UUID
    baseline_run_id: UUID
    candidate_run_id: UUID
    baseline_pass_rate: float
    candidate_pass_rate: float
    delta: float
    verdict: str
    created_at: datetime


class AdapterCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    version: str = Field(default="1", min_length=1, max_length=50)
    base_model_canonical_id: str = Field(min_length=1, max_length=255)
    dataset_id: UUID | None = None
    eval_run_id: UUID | None = None
    eval_comparison_id: UUID | None = None
    artifact_reference: str | None = Field(default=None, max_length=500)


class AdapterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    created_by_user_id: UUID | None = None
    name: str
    version: str
    base_model_canonical_id: str
    dataset_id: UUID | None = None
    eval_run_id: UUID | None = None
    eval_comparison_id: UUID | None = None
    status: str
    artifact_reference: str | None = None
    approved_by_user_id: UUID | None = None
    approval_reference: str | None = None
    promoted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: bool = False
    approval_reference: str | None = Field(default=None, max_length=500)
    eval_comparison_id: UUID | None = None


class TrainingJobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    dataset_id: UUID
    base_model_canonical_id: str = Field(min_length=1, max_length=255)
    adapter_id: UUID | None = None
    method: str = "qlora"
    required_vram_gb: float = Field(gt=0, le=1024)
    hyperparameters: dict[str, Any] = Field(default_factory=dict)


class TrainingJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    created_by_user_id: UUID | None = None
    name: str
    dataset_id: UUID
    base_model_canonical_id: str
    adapter_id: UUID | None = None
    method: str
    required_vram_gb: float
    hyperparameters: dict[str, Any]
    status: str
    status_reason: str | None = None
    approved_by_user_id: UUID | None = None
    approval_reference: str | None = None
    created_at: datetime
    updated_at: datetime

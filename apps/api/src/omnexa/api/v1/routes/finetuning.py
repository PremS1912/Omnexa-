"""Fine-tuning API routes (Phase 27).

Datasets with consent provenance, a deterministic eval harness, adapter
registry metadata with a promotion gate, and training-job records whose
execution is hardware/config gated. No endpoint runs training or calls a
live model (ADR-0023).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.finetuning.deps import get_finetuning_service, get_organization_id
from omnexa.domains.finetuning.schemas import (
    AdapterCreate,
    AdapterResponse,
    ApprovalRequest,
    DatasetCreate,
    DatasetExportRequest,
    DatasetExportResponse,
    DatasetResponse,
    EvalCaseCreate,
    EvalCaseResponse,
    EvalCompareRequest,
    EvalComparisonResponse,
    EvalRunCreate,
    EvalRunResponse,
    EvalSuiteCreate,
    EvalSuiteResponse,
    ExampleResponse,
    ExamplesCreate,
    TrainingJobCreate,
    TrainingJobResponse,
)
from omnexa.domains.finetuning.service import FineTuningService

router = APIRouter(tags=["Fine-tuning"])


def _dataset_response(service_dataset: object, example_count: int) -> DatasetResponse:
    response = DatasetResponse.model_validate(service_dataset)
    response.example_count = example_count
    return response


@router.post("/datasets", response_model=DatasetResponse, status_code=status.HTTP_201_CREATED)
async def create_dataset(
    data: DatasetCreate,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> DatasetResponse:
    org_id = await get_organization_id(request, user, service.session)
    dataset = await service.create_dataset(org_id, data)
    return _dataset_response(dataset, 0)


@router.get("/datasets", response_model=list[DatasetResponse])
async def list_datasets(
    request: Request,
    user: User = Depends(get_current_user),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    service: FineTuningService = Depends(get_finetuning_service),
) -> list[DatasetResponse]:
    org_id = await get_organization_id(request, user, service.session)
    datasets = await service.list_datasets(org_id, limit=limit)
    return [_dataset_response(d, await service.repo.count_examples(org_id, d.id)) for d in datasets]


@router.get("/datasets/{dataset_id}", response_model=DatasetResponse)
async def get_dataset(
    dataset_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> DatasetResponse:
    org_id = await get_organization_id(request, user, service.session)
    dataset = await service.get_dataset(org_id, dataset_id)
    return _dataset_response(dataset, await service.repo.count_examples(org_id, dataset_id))


@router.post(
    "/datasets/{dataset_id}/examples",
    response_model=list[ExampleResponse],
    status_code=status.HTTP_201_CREATED,
)
async def add_examples(
    dataset_id: uuid.UUID,
    data: ExamplesCreate,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> list[ExampleResponse]:
    org_id = await get_organization_id(request, user, service.session)
    examples = await service.add_examples(org_id, dataset_id, data.examples)
    return [ExampleResponse.model_validate(e) for e in examples]


@router.get("/datasets/{dataset_id}/examples", response_model=list[ExampleResponse])
async def list_examples(
    dataset_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> list[ExampleResponse]:
    org_id = await get_organization_id(request, user, service.session)
    examples = await service.list_examples(org_id, dataset_id)
    return [ExampleResponse.model_validate(e) for e in examples]


@router.post("/datasets/{dataset_id}/export", response_model=DatasetExportResponse)
async def export_dataset(
    dataset_id: uuid.UUID,
    data: DatasetExportRequest,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> DatasetExportResponse:
    org_id = await get_organization_id(request, user, service.session)
    return await service.export_dataset(org_id, dataset_id, data)


@router.post("/eval/suites", response_model=EvalSuiteResponse, status_code=status.HTTP_201_CREATED)
async def create_eval_suite(
    data: EvalSuiteCreate,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> EvalSuiteResponse:
    org_id = await get_organization_id(request, user, service.session)
    suite = await service.create_suite(org_id, data)
    response = EvalSuiteResponse.model_validate(suite)
    response.case_count = len(data.cases)
    return response


@router.get("/eval/suites", response_model=list[EvalSuiteResponse])
async def list_eval_suites(
    request: Request,
    user: User = Depends(get_current_user),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    service: FineTuningService = Depends(get_finetuning_service),
) -> list[EvalSuiteResponse]:
    org_id = await get_organization_id(request, user, service.session)
    suites = await service.list_suites(org_id, limit=limit)
    responses = []
    for suite in suites:
        response = EvalSuiteResponse.model_validate(suite)
        response.case_count = await service.repo.count_cases(org_id, suite.id)
        responses.append(response)
    return responses


@router.post(
    "/eval/suites/{suite_id}/cases",
    response_model=EvalCaseResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_eval_case(
    suite_id: uuid.UUID,
    data: EvalCaseCreate,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> EvalCaseResponse:
    org_id = await get_organization_id(request, user, service.session)
    case = await service.add_case(org_id, suite_id, data)
    return EvalCaseResponse.model_validate(case)


@router.get("/eval/suites/{suite_id}/cases", response_model=list[EvalCaseResponse])
async def list_eval_cases(
    suite_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> list[EvalCaseResponse]:
    org_id = await get_organization_id(request, user, service.session)
    cases = await service.list_cases(org_id, suite_id)
    return [EvalCaseResponse.model_validate(c) for c in cases]


@router.post(
    "/eval/suites/{suite_id}/runs",
    response_model=EvalRunResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_eval_run(
    suite_id: uuid.UUID,
    data: EvalRunCreate,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> EvalRunResponse:
    org_id = await get_organization_id(request, user, service.session)
    run = await service.create_run(org_id, suite_id, data)
    return EvalRunResponse.model_validate(run)


@router.get("/eval/suites/{suite_id}/runs", response_model=list[EvalRunResponse])
async def list_eval_runs(
    suite_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> list[EvalRunResponse]:
    org_id = await get_organization_id(request, user, service.session)
    runs = await service.list_runs(org_id, suite_id)
    return [EvalRunResponse.model_validate(r) for r in runs]


@router.post(
    "/eval/runs/{candidate_run_id}/compare",
    response_model=EvalComparisonResponse,
    status_code=status.HTTP_201_CREATED,
)
async def compare_eval_runs(
    candidate_run_id: uuid.UUID,
    data: EvalCompareRequest,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> EvalComparisonResponse:
    org_id = await get_organization_id(request, user, service.session)
    comparison = await service.compare_runs(org_id, candidate_run_id, data.baseline_run_id)
    return EvalComparisonResponse.model_validate(comparison)


@router.post("/adapters", response_model=AdapterResponse, status_code=status.HTTP_201_CREATED)
async def create_adapter(
    data: AdapterCreate,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> AdapterResponse:
    org_id = await get_organization_id(request, user, service.session)
    adapter = await service.create_adapter(org_id, data)
    return AdapterResponse.model_validate(adapter)


@router.get("/adapters", response_model=list[AdapterResponse])
async def list_adapters(
    request: Request,
    user: User = Depends(get_current_user),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    service: FineTuningService = Depends(get_finetuning_service),
) -> list[AdapterResponse]:
    org_id = await get_organization_id(request, user, service.session)
    adapters = await service.list_adapters(org_id, limit=limit)
    return [AdapterResponse.model_validate(a) for a in adapters]


@router.get("/adapters/{adapter_id}", response_model=AdapterResponse)
async def get_adapter(
    adapter_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> AdapterResponse:
    org_id = await get_organization_id(request, user, service.session)
    adapter = await service.get_adapter(org_id, adapter_id)
    return AdapterResponse.model_validate(adapter)


@router.post("/adapters/{adapter_id}/approve", response_model=AdapterResponse)
async def approve_adapter(
    adapter_id: uuid.UUID,
    data: ApprovalRequest,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> AdapterResponse:
    org_id = await get_organization_id(request, user, service.session)
    adapter = await service.decide_adapter(org_id, adapter_id, approve=True, request=data)
    return AdapterResponse.model_validate(adapter)


@router.post("/adapters/{adapter_id}/reject", response_model=AdapterResponse)
async def reject_adapter(
    adapter_id: uuid.UUID,
    data: ApprovalRequest,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> AdapterResponse:
    org_id = await get_organization_id(request, user, service.session)
    adapter = await service.decide_adapter(org_id, adapter_id, approve=False, request=data)
    return AdapterResponse.model_validate(adapter)


@router.post("/adapters/{adapter_id}/promote", response_model=AdapterResponse)
async def promote_adapter(
    adapter_id: uuid.UUID,
    data: ApprovalRequest,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> AdapterResponse:
    org_id = await get_organization_id(request, user, service.session)
    adapter = await service.promote_adapter(org_id, adapter_id, data)
    return AdapterResponse.model_validate(adapter)


@router.post(
    "/training-jobs", response_model=TrainingJobResponse, status_code=status.HTTP_201_CREATED
)
async def create_training_job(
    data: TrainingJobCreate,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> TrainingJobResponse:
    org_id = await get_organization_id(request, user, service.session)
    job = await service.create_job(org_id, data)
    return TrainingJobResponse.model_validate(job)


@router.get("/training-jobs", response_model=list[TrainingJobResponse])
async def list_training_jobs(
    request: Request,
    user: User = Depends(get_current_user),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    service: FineTuningService = Depends(get_finetuning_service),
) -> list[TrainingJobResponse]:
    org_id = await get_organization_id(request, user, service.session)
    jobs = await service.list_jobs(org_id, limit=limit)
    return [TrainingJobResponse.model_validate(j) for j in jobs]


@router.get("/training-jobs/{job_id}", response_model=TrainingJobResponse)
async def get_training_job(
    job_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> TrainingJobResponse:
    org_id = await get_organization_id(request, user, service.session)
    job = await service.get_job(org_id, job_id)
    return TrainingJobResponse.model_validate(job)


@router.post("/training-jobs/{job_id}/submit", response_model=TrainingJobResponse)
async def submit_training_job(
    job_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> TrainingJobResponse:
    org_id = await get_organization_id(request, user, service.session)
    job = await service.submit_job(org_id, job_id)
    return TrainingJobResponse.model_validate(job)


@router.post("/training-jobs/{job_id}/approve", response_model=TrainingJobResponse)
async def approve_training_job(
    job_id: uuid.UUID,
    data: ApprovalRequest,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> TrainingJobResponse:
    org_id = await get_organization_id(request, user, service.session)
    job = await service.approve_job(org_id, job_id, data)
    return TrainingJobResponse.model_validate(job)


@router.post("/training-jobs/{job_id}/start", response_model=TrainingJobResponse)
async def start_training_job(
    job_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> TrainingJobResponse:
    org_id = await get_organization_id(request, user, service.session)
    job = await service.start_job(org_id, job_id)
    return TrainingJobResponse.model_validate(job)


@router.post("/training-jobs/{job_id}/cancel", response_model=TrainingJobResponse)
async def cancel_training_job(
    job_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: FineTuningService = Depends(get_finetuning_service),
) -> TrainingJobResponse:
    org_id = await get_organization_id(request, user, service.session)
    job = await service.cancel_job(org_id, job_id)
    return TrainingJobResponse.model_validate(job)

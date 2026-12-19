"""P27 — Fine-tuning interface tests.

Deterministic, no network, no model/dataset downloads, no training run:
eval scoring uses supplied outputs and training start must land in
``blocked_hardware`` under the default configuration (ADR-0023).
"""

import hashlib
import json
import uuid
from typing import Any

import pytest
from httpx import AsyncClient

from omnexa.domains.finetuning.exceptions import ConsentRequired
from omnexa.domains.finetuning.logic import assign_splits, score_output, validate_consent


@pytest.fixture(autouse=True)
def _platform_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provider/model registry writes are platform-admin only (H3);
    these tests exercise the registry as the platform operator."""
    from omnexa.core.config import Settings

    monkeypatch.setattr(Settings, "is_platform_admin", lambda self, email: True)


async def _register(client: AsyncClient, label: str) -> str:
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    return str(reg.json()["tokens"]["access_token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _base_model(client: AsyncClient, token: str) -> str:
    suffix = uuid.uuid4().hex[:8]
    provider = await client.post(
        "/api/v1/providers",
        json={"name": f"p27-{suffix}", "display_name": "P27 provider"},
        headers=_auth(token),
    )
    assert provider.status_code in (200, 201), provider.text
    canonical = f"p27/base-{suffix}"
    model = await client.post(
        "/api/v1/models",
        json={
            "provider_id": provider.json()["id"],
            "canonical_id": canonical,
            "display_name": "P27 base",
        },
        headers=_auth(token),
    )
    assert model.status_code in (200, 201), model.text
    return canonical


async def _dataset(client: AsyncClient, token: str, **overrides: Any) -> Any:
    body: dict[str, Any] = {
        "name": f"ds-{uuid.uuid4().hex[:8]}",
        "source_type": "synthetic",
        "consent_approved": True,
        "consent_reference": "owner-approval-2026-12-19",
    }
    body.update(overrides)
    return await client.post("/api/v1/finetuning/datasets", json=body, headers=_auth(token))


async def _dataset_with_examples(client: AsyncClient, token: str, count: int = 10) -> str:
    created = await _dataset(client, token)
    assert created.status_code == 201, created.text
    dataset_id = str(created.json()["id"])
    examples = [{"instruction": f"Question {i}?", "response": f"Answer {i}."} for i in range(count)]
    added = await client.post(
        f"/api/v1/finetuning/datasets/{dataset_id}/examples",
        json={"examples": examples},
        headers=_auth(token),
    )
    assert added.status_code == 201, added.text
    return dataset_id


async def _suite_with_runs(client: AsyncClient, token: str) -> tuple[str, str, str, str]:
    """Suite + baseline (0.5) + candidate (1.0) + comparison id."""
    suite = await client.post(
        "/api/v1/finetuning/eval/suites",
        json={
            "name": f"suite-{uuid.uuid4().hex[:8]}",
            "cases": [
                {"prompt": "Capital of France?", "expected": "Paris", "scoring_type": "exact"},
                {"prompt": "Say hello", "expected": "hello", "scoring_type": "contains"},
            ],
        },
        headers=_auth(token),
    )
    assert suite.status_code == 201, suite.text
    suite_id = str(suite.json()["id"])
    cases = await client.get(
        f"/api/v1/finetuning/eval/suites/{suite_id}/cases", headers=_auth(token)
    )
    case_ids = [c["id"] for c in cases.json()]

    async def run(label: str, outputs: dict[str, str]) -> str:
        response = await client.post(
            f"/api/v1/finetuning/eval/suites/{suite_id}/runs",
            json={"label": label, "outputs": outputs},
            headers=_auth(token),
        )
        assert response.status_code == 201, response.text
        return str(response.json()["id"])

    baseline_id = await run("baseline", {case_ids[0]: "Paris", case_ids[1]: "bye"})
    candidate_id = await run("candidate", {case_ids[0]: " Paris ", case_ids[1]: "well hello there"})
    comparison = await client.post(
        f"/api/v1/finetuning/eval/runs/{candidate_id}/compare",
        json={"baseline_run_id": baseline_id},
        headers=_auth(token),
    )
    assert comparison.status_code == 201, comparison.text
    assert comparison.json()["verdict"] == "win"
    return suite_id, baseline_id, candidate_id, str(comparison.json()["id"])


class TestConsentAndValidation:
    @pytest.mark.asyncio
    async def test_unconsented_dataset_rejected(self, async_client: AsyncClient):
        token = await _register(async_client, "p27consent")
        missing = await _dataset(async_client, token, consent_approved=False)
        assert missing.status_code == 422
        assert missing.json()["code"] == "finetuning.consent_required"
        no_ref = await _dataset(async_client, token, consent_reference=None)
        assert no_ref.status_code == 422

    @pytest.mark.asyncio
    async def test_production_and_memory_need_separate_consent(self, async_client: AsyncClient):
        token = await _register(async_client, "p27prod")
        for source in ("production", "memory"):
            rejected = await _dataset(async_client, token, source_type=source)
            assert rejected.status_code == 422, rejected.text
            allowed = await _dataset(
                async_client, token, source_type=source, separate_consent_approved=True
            )
            assert allowed.status_code == 201, allowed.text

    def test_validate_consent_unit(self):
        with pytest.raises(ConsentRequired):
            validate_consent("memory", True, "ref", False)
        validate_consent("memory", True, "ref", True)
        validate_consent("synthetic", True, "ref", False)

    @pytest.mark.asyncio
    async def test_example_validation_duplicates_and_secret_rejection(
        self, async_client: AsyncClient
    ):
        token = await _register(async_client, "p27valid")
        dataset_id = await _dataset_with_examples(async_client, token, count=2)

        duplicate = await async_client.post(
            f"/api/v1/finetuning/datasets/{dataset_id}/examples",
            json={"examples": [{"instruction": "Question 0?", "response": "Answer 0."}]},
            headers=_auth(token),
        )
        assert duplicate.status_code == 409

        empty = await async_client.post(
            f"/api/v1/finetuning/datasets/{dataset_id}/examples",
            json={"examples": [{"instruction": "  ", "response": "x"}]},
            headers=_auth(token),
        )
        assert empty.status_code == 422

        secret = await async_client.post(
            f"/api/v1/finetuning/datasets/{dataset_id}/examples",
            json={
                "examples": [
                    {"instruction": "key?", "response": "api_" + "key=" + "abcd1234" + "efgh5678"}
                ]
            },
            headers=_auth(token),
        )
        assert secret.status_code == 422

        pii = await async_client.post(
            f"/api/v1/finetuning/datasets/{dataset_id}/examples",
            json={
                "examples": [
                    {"instruction": "Contact?", "response": "Mail person@example.com please"}
                ]
            },
            headers=_auth(token),
        )
        assert pii.status_code == 201, pii.text
        assert "possible_pii:email_address" in pii.json()[0]["warnings"]

        messages = await async_client.post(
            f"/api/v1/finetuning/datasets/{dataset_id}/examples",
            json={
                "examples": [
                    {
                        "messages": [
                            {"role": "user", "content": "Hi"},
                            {"role": "assistant", "content": "Hello"},
                        ]
                    }
                ]
            },
            headers=_auth(token),
        )
        assert messages.status_code == 201, messages.text


class TestExport:
    @pytest.mark.asyncio
    async def test_export_checksum_and_deterministic_split(self, async_client: AsyncClient):
        token = await _register(async_client, "p27export")
        dataset_id = await _dataset_with_examples(async_client, token, count=10)
        first = await async_client.post(
            f"/api/v1/finetuning/datasets/{dataset_id}/export",
            json={"validation_ratio": 0.2},
            headers=_auth(token),
        )
        assert first.status_code == 200, first.text
        body = first.json()
        assert body["example_count"] == 10
        assert body["train_count"] == 8
        assert body["validation_count"] == 2
        assert body["checksum_sha256"] == hashlib.sha256(body["content"].encode()).hexdigest()
        lines = [json.loads(line) for line in body["content"].strip().splitlines()]
        assert sum(1 for line in lines if line["split"] == "validation") == 2

        second = await async_client.post(
            f"/api/v1/finetuning/datasets/{dataset_id}/export",
            json={"validation_ratio": 0.2},
            headers=_auth(token),
        )
        assert second.json()["content"] == body["content"]
        assert second.json()["checksum_sha256"] == body["checksum_sha256"]

    @pytest.mark.asyncio
    async def test_empty_dataset_export_rejected(self, async_client: AsyncClient):
        token = await _register(async_client, "p27empty")
        created = await _dataset(async_client, token)
        dataset_id = created.json()["id"]
        export = await async_client.post(
            f"/api/v1/finetuning/datasets/{dataset_id}/export", json={}, headers=_auth(token)
        )
        assert export.status_code == 422

    def test_assign_splits_unit(self):
        hashes = [f"{i:064d}" for i in range(10)]
        splits = assign_splits(hashes, 0.2)
        assert list(splits.values()).count("validation") == 2
        assert assign_splits(hashes, 0.2) == splits
        assert assign_splits([], 0.2) == {}


class TestEvalHarness:
    def test_scoring_unit(self):
        assert score_output("exact", "Paris", " Paris ")
        assert not score_output("exact", "Paris", "paris")
        assert score_output("contains", "hello", "well hello")
        assert score_output("regex", r"^\d+$", "123")
        assert not score_output("regex", r"^\d+$", "12a")
        assert not score_output("exact", "x", None)

    @pytest.mark.asyncio
    async def test_eval_scoring_and_comparison(self, async_client: AsyncClient):
        token = await _register(async_client, "p27eval")
        suite_id, baseline_id, candidate_id, _ = await _suite_with_runs(async_client, token)
        runs = await async_client.get(
            f"/api/v1/finetuning/eval/suites/{suite_id}/runs", headers=_auth(token)
        )
        by_id = {r["id"]: r for r in runs.json()}
        assert by_id[baseline_id]["pass_rate"] == 0.5
        assert by_id[candidate_id]["pass_rate"] == 1.0
        assert len(by_id[candidate_id]["results"]) == 2

        # Reverse comparison loses; self-comparison and bad regex rejected.
        reverse = await async_client.post(
            f"/api/v1/finetuning/eval/runs/{baseline_id}/compare",
            json={"baseline_run_id": candidate_id},
            headers=_auth(token),
        )
        assert reverse.json()["verdict"] == "loss"
        assert reverse.json()["delta"] == -0.5
        bad_regex = await async_client.post(
            f"/api/v1/finetuning/eval/suites/{suite_id}/cases",
            json={"prompt": "x", "expected": "([", "scoring_type": "regex"},
            headers=_auth(token),
        )
        assert bad_regex.status_code == 422


class TestAdapterPromotionGate:
    @pytest.mark.asyncio
    async def test_promotion_requires_eval_win_and_approval(
        self, async_client: AsyncClient, session
    ):
        token = await _register(async_client, "p27adapter")
        canonical = await _base_model(async_client, token)
        dataset_id = await _dataset_with_examples(async_client, token, count=2)
        _, baseline_id, candidate_id, comparison_id = await _suite_with_runs(async_client, token)

        created = await async_client.post(
            "/api/v1/finetuning/adapters",
            json={
                "name": f"adapter-{uuid.uuid4().hex[:8]}",
                "base_model_canonical_id": canonical,
                "dataset_id": dataset_id,
                "eval_run_id": candidate_id,
            },
            headers=_auth(token),
        )
        assert created.status_code == 201, created.text
        adapter_id = created.json()["id"]
        assert created.json()["status"] == "candidate"
        from tests.conftest import make_approver_headers, org_id_for_token

        approver = await make_approver_headers(
            async_client, session, await org_id_for_token(async_client, token)
        )

        # No comparison linked yet -> blocked even with approval.
        blocked = await async_client.post(
            f"/api/v1/finetuning/adapters/{adapter_id}/promote",
            json={"approved": True, "approval_reference": "owner-ok"},
            headers=approver,
        )
        assert blocked.status_code == 409
        # Winning comparison but no explicit approval -> blocked.
        blocked2 = await async_client.post(
            f"/api/v1/finetuning/adapters/{adapter_id}/promote",
            json={"approved": False, "eval_comparison_id": comparison_id},
            headers=approver,
        )
        assert blocked2.status_code == 409
        # Creator cannot approve/promote own adapter (separation of duties).
        self_promote = await async_client.post(
            f"/api/v1/finetuning/adapters/{adapter_id}/promote",
            json={"approved": True, "approval_reference": "self-ok"},
            headers=_auth(token),
        )
        assert self_promote.status_code == 403
        # Distinct admin approves; eval outputs were user-supplied
        # (unverified), so promotion is still blocked.
        adapter_approved = await async_client.post(
            f"/api/v1/finetuning/adapters/{adapter_id}/approve",
            json={"approved": True, "approval_reference": "owner-ok"},
            headers=approver,
        )
        assert adapter_approved.status_code == 200, adapter_approved.text
        promoted = await async_client.post(
            f"/api/v1/finetuning/adapters/{adapter_id}/promote",
            json={
                "approved": True,
                "approval_reference": "owner-ok",
                "eval_comparison_id": comparison_id,
            },
            headers=approver,
        )
        assert promoted.status_code == 409, promoted.text
        assert "unverified" in promoted.text
        assert baseline_id != candidate_id

    @pytest.mark.asyncio
    async def test_promotion_blocked_on_eval_loss_and_unknown_base_model(
        self, async_client: AsyncClient, session
    ):
        token = await _register(async_client, "p27loss")
        canonical = await _base_model(async_client, token)
        _, baseline_id, candidate_id, _ = await _suite_with_runs(async_client, token)
        loss = await async_client.post(
            f"/api/v1/finetuning/eval/runs/{baseline_id}/compare",
            json={"baseline_run_id": candidate_id},
            headers=_auth(token),
        )
        created = await async_client.post(
            "/api/v1/finetuning/adapters",
            json={
                "name": f"adapter-{uuid.uuid4().hex[:8]}",
                "base_model_canonical_id": canonical,
                "eval_comparison_id": loss.json()["id"],
            },
            headers=_auth(token),
        )
        adapter_id = created.json()["id"]
        from tests.conftest import make_approver_headers, org_id_for_token

        approver = await make_approver_headers(
            async_client, session, await org_id_for_token(async_client, token)
        )
        # Approve first (promotion now requires approved status), then the
        # eval-loss gate must still block promotion.
        adapter_approved = await async_client.post(
            f"/api/v1/finetuning/adapters/{adapter_id}/approve",
            json={"approved": True, "approval_reference": "owner-ok"},
            headers=approver,
        )
        assert adapter_approved.status_code == 200, adapter_approved.text
        blocked = await async_client.post(
            f"/api/v1/finetuning/adapters/{adapter_id}/promote",
            json={"approved": True, "approval_reference": "owner-ok"},
            headers=approver,
        )
        assert blocked.status_code == 409

        unknown = await async_client.post(
            "/api/v1/finetuning/adapters",
            json={"name": "x", "base_model_canonical_id": "nope/not-registered"},
            headers=_auth(token),
        )
        assert unknown.status_code == 422


class TestTrainingJobStateMachine:
    @pytest.mark.asyncio
    async def test_approval_gate_and_hardware_block(self, async_client: AsyncClient, session):
        token = await _register(async_client, "p27job")
        canonical = await _base_model(async_client, token)
        dataset_id = await _dataset_with_examples(async_client, token, count=2)
        created = await async_client.post(
            "/api/v1/finetuning/training-jobs",
            json={
                "name": f"job-{uuid.uuid4().hex[:8]}",
                "dataset_id": dataset_id,
                "base_model_canonical_id": canonical,
                "method": "qlora",
                "required_vram_gb": 24,
            },
            headers=_auth(token),
        )
        assert created.status_code == 201, created.text
        job_id = created.json()["id"]
        assert created.json()["status"] == "draft"
        from tests.conftest import make_approver_headers, org_id_for_token

        approver = await make_approver_headers(
            async_client, session, await org_id_for_token(async_client, token)
        )

        # Cannot start or approve from draft.
        start = await async_client.post(
            f"/api/v1/finetuning/training-jobs/{job_id}/start", headers=_auth(token)
        )
        assert start.status_code == 409
        approve = await async_client.post(
            f"/api/v1/finetuning/training-jobs/{job_id}/approve",
            json={"approved": True, "approval_reference": "owner-ok"},
            headers=approver,
        )
        assert approve.status_code == 409

        submitted = await async_client.post(
            f"/api/v1/finetuning/training-jobs/{job_id}/submit", headers=_auth(token)
        )
        assert submitted.json()["status"] == "pending_approval"

        # Approval must be explicit.
        vague = await async_client.post(
            f"/api/v1/finetuning/training-jobs/{job_id}/approve",
            json={"approved": False},
            headers=approver,
        )
        assert vague.status_code == 409
        approved = await async_client.post(
            f"/api/v1/finetuning/training-jobs/{job_id}/approve",
            json={"approved": True, "approval_reference": "owner-ok"},
            headers=approver,
        )
        assert approved.json()["status"] == "approved"

        # Default config: TRAINING_ENABLED=false -> blocked, never fake success.
        started = await async_client.post(
            f"/api/v1/finetuning/training-jobs/{job_id}/start", headers=_auth(token)
        )
        assert started.status_code == 200, started.text
        assert started.json()["status"] == "blocked_hardware"
        assert "TRAINING_ENABLED=false" in started.json()["status_reason"]
        assert "No training was run" in started.json()["status_reason"]

        cancelled = await async_client.post(
            f"/api/v1/finetuning/training-jobs/{job_id}/cancel", headers=_auth(token)
        )
        assert cancelled.json()["status"] == "cancelled"


class TestTenantIsolation:
    @pytest.mark.asyncio
    async def test_other_tenant_cannot_see_resources(self, async_client: AsyncClient):
        owner = await _register(async_client, "p27owner")
        intruder = await _register(async_client, "p27intruder")
        dataset_id = await _dataset_with_examples(async_client, owner, count=2)
        suite_id, _, candidate_id, _ = await _suite_with_runs(async_client, owner)

        for path in (
            f"/api/v1/finetuning/datasets/{dataset_id}",
            f"/api/v1/finetuning/datasets/{dataset_id}/examples",
            f"/api/v1/finetuning/eval/suites/{suite_id}/cases",
            f"/api/v1/finetuning/eval/suites/{suite_id}/runs",
        ):
            response = await async_client.get(path, headers=_auth(intruder))
            assert response.status_code == 404, (path, response.text)

        export = await async_client.post(
            f"/api/v1/finetuning/datasets/{dataset_id}/export",
            json={},
            headers=_auth(intruder),
        )
        assert export.status_code == 404
        datasets = await async_client.get("/api/v1/finetuning/datasets", headers=_auth(intruder))
        assert all(d["id"] != dataset_id for d in datasets.json())
        assert candidate_id

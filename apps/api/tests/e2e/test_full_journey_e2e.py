"""API-level end-to-end journey (marked ``e2e``).

One continuous user story through the real HTTP surface and a real
PostgreSQL database (embedded pgserver locally, CI Postgres in CI):
register -> login -> organisation -> file upload -> RAG index/query
with a structural citation -> memory create/recall -> agent run on the
test provider (test-only, never production) -> delegation child
completes -> web search fails closed without a provider key.

Run with: ``pytest -m e2e`` (from apps/api, PYTHONPATH=src).
"""

import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from omnexa.domains.files.deps import get_file_storage
from omnexa.domains.files.storage import LocalDiskStorage
from omnexa.main import app

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _e2e_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Explicit test-only wiring: the deterministic test provider is
    # forbidden in production (select_gateway_from_settings), search has
    # search explicitly disabled (no key would use the DuckDuckGo
    # fallback), and RAG uses the default JSONB vector path.
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("AI_PROVIDER", "test")
    monkeypatch.setenv("SEARCH_PROVIDER", "disabled")
    monkeypatch.setenv("SEARCH_API_KEY", "")
    monkeypatch.setenv("RAG_VECTOR_STORE", "jsonb")
    app.dependency_overrides[get_file_storage] = lambda: LocalDiskStorage(tmp_path / "files")
    yield
    app.dependency_overrides.pop(get_file_storage, None)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_full_user_journey(async_client: AsyncClient) -> None:
    suffix = uuid.uuid4().hex[:10]
    email = f"e2e-{suffix}@example.com"
    password = "password123"

    # --- register -> login -------------------------------------------------
    registered = await async_client.post(
        "/api/v1/auth/register", json={"email": email, "password": password}
    )
    assert registered.status_code == 201, registered.text
    assert registered.json()["tokens"]["access_token"]

    login = await async_client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert login.status_code == 200, login.text
    # Login returns the token pair directly (register nests it).
    token = str(login.json()["access_token"])
    headers = _auth(token)

    me = await async_client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    assert me.json()["email"] == email

    # --- organisation ------------------------------------------------------
    my_orgs = await async_client.get("/api/v1/organizations/me", headers=headers)
    assert my_orgs.status_code == 200, my_orgs.text
    assert len(my_orgs.json()["organizations"]) >= 1

    created_org = await async_client.post(
        "/api/v1/organizations",
        headers=headers,
        json={"name": f"E2E Org {suffix}", "slug": f"e2e-org-{suffix}"},
    )
    assert created_org.status_code == 201, created_org.text
    assert created_org.json()["organization"]["slug"] == f"e2e-org-{suffix}"

    # --- file upload -> RAG index -> cited retrieval -----------------------
    document = (
        "OMNEXA pricing guide. The starter plan costs 999 rupees per month "
        "and includes Salesforce Agentforce automation for small teams. "
        "The growth plan costs 2999 rupees per month with Data 360 sync."
    )
    uploaded = await async_client.post(
        "/api/v1/files",
        headers=headers,
        files={"file": ("pricing-guide.txt", document.encode(), "text/plain")},
    )
    assert uploaded.status_code == 201, uploaded.text
    file_id = uploaded.json()["id"]

    indexed = await async_client.post(f"/api/v1/rag/files/{file_id}/index", headers=headers)
    assert indexed.status_code == 201, indexed.text
    assert indexed.json()["status"] == "ready"
    assert indexed.json()["chunk_count"] >= 1

    retrieved = await async_client.post(
        "/api/v1/rag/retrieve",
        headers=headers,
        json={"query": "starter plan pricing rupees", "top_k": 3},
    )
    assert retrieved.status_code == 200, retrieved.text
    results = retrieved.json()["results"]
    assert results, "expected at least one retrieved chunk"
    top = results[0]
    assert top["score"] > 0
    assert "999 rupees" in top["text"]
    citation = top["citation"]
    assert citation["file_id"] == file_id
    assert citation["filename"] == "pricing-guide.txt"
    assert citation["chunk_id"]
    assert document[citation["char_start"] : citation["char_end"]] == top["text"]

    # --- memory create -> recall -------------------------------------------
    memory = await async_client.post(
        "/api/v1/memory",
        headers=headers,
        json={
            "content": "Prefers Tamil explanations for Salesforce Agentforce topics",
            "kind": "preference",
            "source": "explicit_user",
        },
    )
    assert memory.status_code == 201, memory.text
    memory_id = memory.json()["id"]

    recalled = await async_client.get(
        "/api/v1/memory/search", headers=headers, params={"q": "Tamil Salesforce"}
    )
    assert recalled.status_code == 200, recalled.text
    assert memory_id in [item["id"] for item in recalled.json()["items"]]

    # --- agent run (test provider, test-only) ------------------------------
    parent = await _create_agent(
        async_client,
        headers,
        name=f"e2e-parent-{suffix}",
        can_delegate=True,
        allowed_tools=["calc.evaluate"],
    )
    child = await _create_agent(
        async_client,
        headers,
        name=f"e2e-child-{suffix}",
        can_delegate=True,
        allowed_tools=["calc.evaluate"],
    )

    run = await async_client.post(
        f"/api/v1/agents/{parent}/runs",
        headers=headers,
        # execute=False: create pending, drive explicitly via /resume
        # (default execute=True starts the loop in the background).
        json={"goal": "Summarise the pricing guide", "execute": False},
    )
    assert run.status_code == 202, run.text
    run_id = run.json()["id"]

    resumed = await async_client.post(f"/api/v1/agents/runs/{run_id}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "completed", resumed.text

    steps = await async_client.get(f"/api/v1/agents/runs/{run_id}/steps", headers=headers)
    assert steps.status_code == 200, steps.text
    assert len(steps.json()) >= 1

    # --- delegation: child run completes ------------------------------------
    parent_run = await async_client.post(
        f"/api/v1/agents/{parent}/runs",
        headers=headers,
        # Delegation parent is driven through /delegate, not background.
        json={"goal": "Delegate a subtask", "execute": False},
    )
    assert parent_run.status_code == 202, parent_run.text
    parent_run_id = parent_run.json()["id"]

    delegated = await async_client.post(
        f"/api/v1/agents/runs/{parent_run_id}/delegate",
        headers=headers,
        json={"child_agent_id": child, "goal": "compute the thing"},
    )
    assert delegated.status_code == 201, delegated.text
    assert delegated.json()["status"] == "completed", delegated.text
    assert delegated.json()["result"]["status"] == "completed"

    children = await async_client.get(
        f"/api/v1/agents/runs/{parent_run_id}/children", headers=headers
    )
    assert children.status_code == 200, children.text
    assert len(children.json()) == 1
    assert children.json()[0]["status"] == "completed"
    assert children.json()[0]["parent_run_id"] == parent_run_id

    # --- search is 503 when explicitly disabled ----------------------------
    search = await async_client.post(
        "/api/v1/search", headers=headers, json={"query": "salesforce agentforce"}
    )
    assert search.status_code == 503, search.text
    assert search.json()["code"] == "search.not_configured"

    search_status = await async_client.get("/api/v1/search/status", headers=headers)
    assert search_status.status_code == 200, search_status.text
    assert search_status.json()["available"] is False
    assert search_status.json()["provider"] is None


async def _create_agent(client: AsyncClient, headers: dict[str, str], **payload: Any) -> str:
    response = await client.post("/api/v1/agents", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])

"""P9 — Memory tests.

Explicit writes, organisation+user scope isolation (including the
membership-verified X-Organization-ID path), keyword ranking, expiry,
idempotent delete and bounded recall_for_context.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.auth.models import Organization, User
from omnexa.domains.memory.exceptions import MemoryNotFound
from omnexa.domains.memory.models import MemoryKind, MemoryRecord, MemorySource
from omnexa.domains.memory.schemas import MemoryCreateRequest
from omnexa.domains.memory.service import MAX_RECALL_LIMIT, MemoryService


async def _register(client: AsyncClient, label: str) -> str:
    email = f"{label}-{uuid.uuid4().hex[:8]}@example.com"
    reg = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "password123"}
    )
    assert reg.status_code in (200, 201), reg.text
    return str(reg.json()["tokens"]["access_token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _org_and_user(session: AsyncSession, label: str) -> tuple[uuid.UUID, uuid.UUID]:
    org = Organization(id=uuid.uuid4(), name=label, slug=f"{label}-{uuid.uuid4().hex[:8]}")
    user = User(
        id=uuid.uuid4(),
        email=f"{label}-{uuid.uuid4().hex[:8]}@example.com",
        password_hash="not-a-real-hash",
    )
    session.add_all([org, user])
    await session.flush()
    return org.id, user.id


@pytest.mark.asyncio
async def test_memory_crud_and_search_via_api(async_client: AsyncClient) -> None:
    token = await _register(async_client, "p9crud")

    created = await async_client.post(
        "/api/v1/memory",
        headers=_auth(token),
        json={
            "content": "Prefers Tamil explanations for Salesforce topics",
            "kind": "preference",
            "source": "explicit_user",
            "source_ref": "conversation:abc",
            "confidence": 0.9,
        },
    )
    assert created.status_code == 201, created.text
    record = created.json()
    assert record["kind"] == "preference"
    assert record["source"] == "explicit_user"
    assert record["source_ref"] == "conversation:abc"
    record_id = record["id"]

    await async_client.post(
        "/api/v1/memory",
        headers=_auth(token),
        json={"content": "Salesforce Agentforce launch is in January", "kind": "fact"},
    )

    listed = await async_client.get("/api/v1/memory", headers=_auth(token))
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 2

    filtered = await async_client.get(
        "/api/v1/memory", headers=_auth(token), params={"kind": "preference"}
    )
    assert [i["id"] for i in filtered.json()["items"]] == [record_id]

    got = await async_client.get(f"/api/v1/memory/{record_id}", headers=_auth(token))
    assert got.status_code == 200
    assert got.json()["content"].startswith("Prefers Tamil")

    searched = await async_client.get(
        "/api/v1/memory/search", headers=_auth(token), params={"q": "salesforce tamil"}
    )
    assert searched.status_code == 200, searched.text
    body = searched.json()
    # Both match "salesforce"; only the preference also matches "tamil",
    # so it ranks first with score 2.
    assert body["total"] == 2
    assert body["items"][0]["id"] == record_id
    assert body["scores"] == [2, 1]

    patched = await async_client.patch(
        f"/api/v1/memory/{record_id}",
        headers=_auth(token),
        json={"content": "Prefers simple English explanations"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["content"] == "Prefers simple English explanations"

    deleted = await async_client.delete(f"/api/v1/memory/{record_id}", headers=_auth(token))
    assert deleted.status_code == 204
    # Idempotent: deleting again is not an error.
    deleted_again = await async_client.delete(f"/api/v1/memory/{record_id}", headers=_auth(token))
    assert deleted_again.status_code == 204
    gone = await async_client.get(f"/api/v1/memory/{record_id}", headers=_auth(token))
    assert gone.status_code == 404
    assert gone.json()["code"] == "memory.not_found"


@pytest.mark.asyncio
async def test_memory_isolation_between_users_and_orgs(async_client: AsyncClient) -> None:
    token_a = await _register(async_client, "p9isoa")
    token_b = await _register(async_client, "p9isob")

    created = await async_client.post(
        "/api/v1/memory", headers=_auth(token_a), json={"content": "A private launch plan"}
    )
    assert created.status_code == 201, created.text
    record = created.json()

    # Another user (own org) cannot read, search, patch or delete it.
    got = await async_client.get(f"/api/v1/memory/{record['id']}", headers=_auth(token_b))
    assert got.status_code == 404
    searched = await async_client.get(
        "/api/v1/memory/search", headers=_auth(token_b), params={"q": "private launch"}
    )
    assert searched.json()["total"] == 0
    listed = await async_client.get("/api/v1/memory", headers=_auth(token_b))
    assert listed.json()["total"] == 0
    patched = await async_client.patch(
        f"/api/v1/memory/{record['id']}", headers=_auth(token_b), json={"content": "hijack"}
    )
    assert patched.status_code == 404
    deleted = await async_client.delete(f"/api/v1/memory/{record['id']}", headers=_auth(token_b))
    assert deleted.status_code == 204  # idempotent, deletes nothing
    still_there = await async_client.get(f"/api/v1/memory/{record['id']}", headers=_auth(token_a))
    assert still_there.status_code == 200
    assert still_there.json()["content"] == "A private launch plan"

    # X-Organization-ID naming A's org grants B nothing (no membership).
    forged = await async_client.get(
        "/api/v1/memory",
        headers={**_auth(token_b), "X-Organization-ID": record["organization_id"]},
    )
    assert forged.status_code == 403, forged.text

    # Unauthenticated access is rejected.
    anon = await async_client.get("/api/v1/memory")
    assert anon.status_code in (401, 403)


@pytest.mark.asyncio
async def test_memory_validation(async_client: AsyncClient) -> None:
    token = await _register(async_client, "p9valid")
    blank = await async_client.post("/api/v1/memory", headers=_auth(token), json={"content": "   "})
    assert blank.status_code == 422
    bad_kind = await async_client.post(
        "/api/v1/memory", headers=_auth(token), json={"content": "x", "kind": "secret"}
    )
    assert bad_kind.status_code == 422
    bad_source = await async_client.post(
        "/api/v1/memory", headers=_auth(token), json={"content": "x", "source": "model_output"}
    )
    assert bad_source.status_code == 422
    past_expiry = await async_client.post(
        "/api/v1/memory",
        headers=_auth(token),
        json={
            "content": "already stale",
            "expires_at": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
        },
    )
    assert past_expiry.status_code == 422
    assert past_expiry.json()["code"] == "memory.validation_failed"


@pytest.mark.asyncio
async def test_recall_for_context_bounds_expiry_and_scope(session: AsyncSession) -> None:
    org_id, user_id = await _org_and_user(session, "p9recall")
    other_org, other_user = await _org_and_user(session, "p9other")
    service = MemoryService(session)

    await service.write(
        org_id,
        user_id,
        MemoryCreateRequest(
            content="Chennai office opens in March",
            kind=MemoryKind.FACT,
            source=MemorySource.CONVERSATION,
            source_ref="conversation:1",
        ),
    )
    await service.write(
        org_id, user_id, MemoryCreateRequest(content="Chennai hiring plan for March")
    )
    await service.write(
        other_org, other_user, MemoryCreateRequest(content="Chennai March secret of another org")
    )
    # Expired record: inserted directly (write() rejects past expiry).
    session.add(
        MemoryRecord(
            organization_id=org_id,
            user_id=user_id,
            kind="fact",
            content="Chennai March expired note",
            source="explicit_user",
            confidence=1.0,
            metadata_json={},
            expires_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=1),
        )
    )
    await session.flush()

    recalled = await service.recall_for_context(org_id, user_id, "chennai march", limit=10)
    assert len(recalled) == 2
    assert all(r.organization_id == org_id and r.user_id == user_id for r in recalled)
    assert all("expired" not in r.content for r in recalled)

    # No query: most recent first, still scoped and bounded.
    recent = await service.recall_for_context(org_id, user_id, "", limit=1)
    assert len(recent) == 1

    # Limit is clamped to the recall ceiling.
    for i in range(MAX_RECALL_LIMIT + 5):
        await service.write(org_id, user_id, MemoryCreateRequest(content=f"bulk note {i}"))
    clamped = await service.recall_for_context(org_id, user_id, "bulk", limit=10000)
    assert len(clamped) == MAX_RECALL_LIMIT

    # Same org, different user: nothing.
    stranger = await service.recall_for_context(org_id, other_user, "chennai", limit=10)
    assert stranger == []

    with pytest.raises(MemoryNotFound):
        await service.get(org_id, other_user, recalled[0].id)


@pytest.mark.asyncio
async def test_keyword_search_escapes_like_wildcards(session: AsyncSession) -> None:
    org_id, user_id = await _org_and_user(session, "p9like")
    service = MemoryService(session)
    await service.write(org_id, user_id, MemoryCreateRequest(content="code a_b today"))
    await service.write(org_id, user_id, MemoryCreateRequest(content="code axb today"))

    results = await service.search(org_id, user_id, "a_b")
    assert [r.content for r, _ in results] == ["code a_b today"]

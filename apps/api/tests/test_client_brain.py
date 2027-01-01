"""Client Brain + Instagram creator tests.

No PostgreSQL is assumed: the service's data-access methods are backed
by an in-memory store and the router is mounted on a throwaway app
(the parent router owns real mounting), with org selection via header
standing in for the membership-verified dependency. Business rules,
gates, template generation and org scoping are exercised for real.
"""

import importlib.util
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from omnexa.api.v1.routes import client_brain as client_brain_routes
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.client_brain.models import ClientProfile, CreatorItem
from omnexa.domains.client_brain.service import (
    ClientBrainService,
    completeness_of,
    gate_for,
    missing_fields,
)
from omnexa.domains.memory.deps import get_organization_id

ORG_A = uuid.UUID("11111111-1111-1111-1111-111111111111")
ORG_B = uuid.UUID("22222222-2222-2222-2222-222222222222")
BASE = "/api/v1/client-brain"

FULL_CREATOR = {
    "client_type": "instagram_creator",
    "name": "Hanvik Daily Tales",
    "niche": "baby daily moments",
    "audience": "young parents",
    "offer": "daily baby reels",
    "language": "Tamil",
    "goals": "grow followers",
    "channels": ["instagram", "youtube"],
    "instagram_handle": "@hanvik_dailytales",
    "constraints": "never show distressing moments",
    "confirmed": True,
    "content_type": "reels",
    "posting_capacity": "1 per day",
    "face_on_camera": False,
    "liked_creators": ["some creator"],
    "avoid_topics": ["politics"],
}


class InMemoryClientBrainService(ClientBrainService):
    """Same business logic, dict-backed storage."""

    def __init__(self) -> None:
        self.profiles: dict[uuid.UUID, ClientProfile] = {}
        self.items: dict[uuid.UUID, CreatorItem] = {}

    async def _fetch_profile(self, organization_id: uuid.UUID) -> ClientProfile | None:
        return self.profiles.get(organization_id)

    async def _fetch_items(
        self, organization_id: uuid.UUID, kind: str | None = None
    ) -> list[CreatorItem]:
        items = [
            i
            for i in self.items.values()
            if i.organization_id == organization_id and (kind is None or i.kind == kind)
        ]
        return sorted(items, key=lambda i: (i.created_at, i.scheduled_date or date.min))

    async def _fetch_item(
        self, organization_id: uuid.UUID, item_id: uuid.UUID
    ) -> CreatorItem | None:
        item = self.items.get(item_id)
        return item if item is not None and item.organization_id == organization_id else None

    async def _save(self, obj: Any) -> Any:
        now = datetime.now(UTC).replace(tzinfo=None)
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        if getattr(obj, "created_at", None) is None:
            obj.created_at = now
        if getattr(obj, "updated_at", None) is None:
            obj.updated_at = now
        if isinstance(obj, ClientProfile):
            self.profiles[obj.organization_id] = obj
        else:
            self.items[obj.id] = obj
        return obj

    async def _save_all(self, objs: list[Any]) -> list[Any]:
        return [await self._save(o) for o in objs]


@pytest.fixture()
def service() -> InMemoryClientBrainService:
    return InMemoryClientBrainService()


@pytest_asyncio.fixture()
async def client(service: InMemoryClientBrainService):
    app = FastAPI()
    app.include_router(client_brain_routes.router, prefix=BASE)

    async def _org(request: Request) -> uuid.UUID:
        header = request.headers.get("x-organization-id")
        return uuid.UUID(header) if header else ORG_A

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=uuid.uuid4())
    app.dependency_overrides[get_organization_id] = _org
    app.dependency_overrides[client_brain_routes.get_client_brain_service] = lambda: service
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def _org_b() -> dict[str, str]:
    return {"X-Organization-ID": str(ORG_B)}


# -- pure completeness / gates -------------------------------------------


def test_gate_boundaries() -> None:
    assert [gate_for(x) for x in (0, 39, 40, 69, 70, 89, 90, 100)] == [
        "discovery",
        "discovery",
        "draft_only",
        "draft_only",
        "strategy_with_approval",
        "strategy_with_approval",
        "full",
        "full",
    ]


def test_completeness_none_and_creator_denominator() -> None:
    assert completeness_of(None) == 0
    assert "niche" in missing_fields(None)
    profile = ClientProfile(
        organization_id=ORG_A,
        client_type="instagram_creator",
        name="X",
        niche="n",
        audience="a",
        offer="o",
        language="Tamil",
        goals="g",
        channels=["instagram"],
        instagram_handle="x",
        constraints="c",
        confirmed=True,
        creator_fields={},
    )
    # 11 base fields filled, 5 creator fields missing -> 69% draft_only.
    assert completeness_of(profile) == 69
    assert gate_for(completeness_of(profile)) == "draft_only"
    profile.creator_fields = {
        "content_type": "reels",
        "posting_capacity": "daily",
        "face_on_camera": False,  # a real answer, not missing
        "liked_creators": ["y"],
        "avoid_topics": ["z"],
    }
    assert completeness_of(profile) == 100
    assert missing_fields(profile) == []


def test_migration_chain() -> None:
    path = Path(__file__).parent.parent / "migrations" / "versions" / "0031_client_brain.py"
    spec = importlib.util.spec_from_file_location("migration_0031", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "0031"
    assert module.down_revision == "0030"


# -- API: profile ----------------------------------------------------------


@pytest.mark.asyncio
async def test_get_empty_profile_shape(client: AsyncClient) -> None:
    resp = await client.get(BASE)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["profile"] is None
    assert body["completeness"] == 0
    assert body["gate"] == "discovery"
    assert "niche" in body["missing"]
    assert any(q["field"] == "niche" and q["question"] for q in body["missing_questions"])


@pytest.mark.asyncio
async def test_put_full_creator_profile_reaches_full_gate(client: AsyncClient) -> None:
    resp = await client.put(BASE, json=FULL_CREATOR)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["completeness"] == 100
    assert body["gate"] == "full"
    assert body["missing"] == []
    profile = body["profile"]
    assert profile["instagram_handle"] == "hanvik_dailytales"  # @ stripped
    assert profile["face_on_camera"] is False
    assert profile["creator_fields"]["content_type"] == "reels"
    assert profile["avoid_topics"] == ["politics"]


@pytest.mark.asyncio
async def test_put_partial_and_normalization(client: AsyncClient) -> None:
    resp = await client.put(
        BASE,
        json={
            "client_type": "business",
            "name": "Bakery",
            "goals": ["more orders", "repeat customers"],
            "channels": "instagram, whatsapp",
            "creator_fields": {"content_type": "photos"},
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["profile"]["goals"] == "more orders, repeat customers"
    assert body["profile"]["channels"] == ["instagram", "whatsapp"]
    assert body["completeness"] < 40
    assert body["gate"] == "discovery"
    assert "audience" in body["missing"]


@pytest.mark.asyncio
async def test_context_pack_confirmed_vs_unconfirmed(client: AsyncClient) -> None:
    await client.put(BASE, json={**FULL_CREATOR, "confirmed": False})
    pack = (await client.get(f"{BASE}/context-pack")).json()
    assert pack["confirmed_facts"] == {}
    assert pack["unconfirmed_facts"]["niche"] == "baby daily moments"
    assert "do not invent" in pack["instruction"]
    assert pack["missing"] == ["confirmed"]

    await client.put(BASE, json={"confirmed": True})
    pack = (await client.get(f"{BASE}/context-pack")).json()
    assert pack["confirmed_facts"]["niche"] == "baby daily moments"
    assert pack["confirmed_facts"]["avoid_topics"] == ["politics"]
    assert pack["unconfirmed_facts"] == {}
    assert pack["gate"] == "full"


# -- API: strategy / calendar ----------------------------------------------


@pytest.mark.asyncio
async def test_strategy_blocked_below_40_with_missing(client: AsyncClient) -> None:
    await client.put(BASE, json={"client_type": "instagram_creator", "name": "X"})
    resp = await client.post(f"{BASE}/creator/strategy")
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert detail["code"] == "client_brain.incomplete_profile"
    assert "niche" in detail["missing"]
    assert detail["missing_questions"]
    cal = await client.post(f"{BASE}/creator/calendar", json={"days": 7})
    assert cal.status_code == 422, cal.text


@pytest.mark.asyncio
async def test_strategy_and_calendar_template(client: AsyncClient) -> None:
    await client.put(BASE, json=FULL_CREATOR)
    resp = await client.post(f"{BASE}/creator/strategy")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["source"] == "template"
    kinds = [i["kind"] for i in body["items"]]
    assert kinds.count("pillar") == 4
    assert kinds.count("hook") == 6
    assert all(i["status"] == "draft" for i in body["items"])
    assert all(i["body"]["source"] == "template" for i in body["items"])
    assert any("baby daily moments" in i["title"] for i in body["items"])

    cal = await client.post(f"{BASE}/creator/calendar", json={"days": 7})
    assert cal.status_code == 201, cal.text
    items = cal.json()["items"]
    assert len(items) == 7
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    assert items[0]["scheduled_date"] == tomorrow.isoformat()
    assert items[-1]["scheduled_date"] == (tomorrow + timedelta(days=6)).isoformat()
    assert all(i["body"]["source"] == "template" for i in items)

    bad = await client.post(f"{BASE}/creator/calendar", json={"days": 14})
    assert bad.status_code == 422


# -- API: items, export, metrics, publish -----------------------------------


@pytest.mark.asyncio
async def test_items_patch_approve_reject_and_filter(client: AsyncClient) -> None:
    await client.put(BASE, json=FULL_CREATOR)
    strategy = (await client.post(f"{BASE}/creator/strategy")).json()
    pillar = next(i for i in strategy["items"] if i["kind"] == "pillar")
    hook = next(i for i in strategy["items"] if i["kind"] == "hook")

    approved = await client.patch(
        f"{BASE}/creator/items/{pillar['id']}", json={"status": "approved"}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    rejected = await client.patch(
        f"{BASE}/creator/items/{hook['id']}",
        json={"status": "rejected", "title": "New hook", "body": "plain text body"},
    )
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["title"] == "New hook"
    assert rejected.json()["body"] == {"text": "plain text body"}

    pillars = (await client.get(f"{BASE}/creator/items", params={"kind": "pillar"})).json()
    assert len(pillars["items"]) == 4
    assert all(i["kind"] == "pillar" for i in pillars["items"])


@pytest.mark.asyncio
async def test_export_pack(client: AsyncClient) -> None:
    await client.put(BASE, json=FULL_CREATOR)
    await client.post(f"{BASE}/creator/strategy")
    await client.post(f"{BASE}/creator/calendar", json={"days": 7})
    resp = await client.get(f"{BASE}/creator/export")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "CONTENT PILLARS" in body["text"]
    assert "CALENDAR" in body["text"]
    assert "baby daily moments" in body["text"]
    assert len(body["items"]) == 17


@pytest.mark.asyncio
async def test_metrics_create_metric_and_learning(client: AsyncClient) -> None:
    await client.put(BASE, json=FULL_CREATOR)
    strategy = (await client.post(f"{BASE}/creator/strategy")).json()
    hook = next(i for i in strategy["items"] if i["kind"] == "hook")
    resp = await client.post(
        f"{BASE}/creator/metrics",
        json={
            "item_id": hook["id"],
            "views": 10000,
            "likes": 800,
            "comments": 40,
            "saves": 600,
            "shares": 200,
            "note": "posted at 7pm",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["metric"]["kind"] == "metric"
    assert body["metric"]["body"]["engagement"] == 1640
    assert body["learning"]["kind"] == "learning"
    assert "save-worthy" in body["learning"]["body"]["learning"]
    # Constraints are user-stated and never auto-edited by learnings.
    profile = (await client.get(BASE)).json()["profile"]
    assert profile["constraints"] == FULL_CREATOR["constraints"]

    missing_item = await client.post(
        f"{BASE}/creator/metrics", json={"item_id": str(uuid.uuid4()), "views": 1}
    )
    assert missing_item.status_code == 404


@pytest.mark.asyncio
async def test_publish_honestly_blocked(client: AsyncClient) -> None:
    await client.put(BASE, json=FULL_CREATOR)
    strategy = (await client.post(f"{BASE}/creator/strategy")).json()
    item_id = strategy["items"][0]["id"]
    resp = await client.post(f"{BASE}/creator/publish", json={"item_id": item_id})
    assert resp.status_code == 409, resp.text
    detail = resp.json()["detail"]
    assert detail["code"] == "meta_oauth_required"
    assert "OAuth" in detail["message"]

    unknown = await client.post(f"{BASE}/creator/publish", json={"item_id": str(uuid.uuid4())})
    assert unknown.status_code == 404


@pytest.mark.asyncio
async def test_org_isolation(client: AsyncClient) -> None:
    await client.put(BASE, json=FULL_CREATOR)
    strategy = (await client.post(f"{BASE}/creator/strategy")).json()
    item_id = strategy["items"][0]["id"]

    other = (await client.get(BASE, headers=_org_b())).json()
    assert other["profile"] is None
    assert other["completeness"] == 0
    items_b = (await client.get(f"{BASE}/creator/items", headers=_org_b())).json()
    assert items_b["items"] == []
    patch_b = await client.patch(
        f"{BASE}/creator/items/{item_id}",
        json={"status": "approved"},
        headers=_org_b(),
    )
    assert patch_b.status_code == 404
    publish_b = await client.post(
        f"{BASE}/creator/publish", json={"item_id": item_id}, headers=_org_b()
    )
    assert publish_b.status_code == 404

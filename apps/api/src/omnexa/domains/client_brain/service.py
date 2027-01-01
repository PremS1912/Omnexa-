"""Client Brain service: understanding first, then creator artefacts.

Completeness is computed from required discovery fields; the gate
derived from it decides how far OMNEXA may act:

- 0–39   ``discovery``              ask questions, do not create strategy
- 40–69  ``draft_only``             drafts only, nothing final
- 70–89  ``strategy_with_approval`` strategy allowed, approval required
- 90–100 ``full``                   full assistance

Strategy/calendar generation is a deterministic template built only
from profile facts the user supplied, labelled ``source="template"``
in every item body — it never pretends to be AI output and never
invents facts about the client. Publishing is honestly blocked until
Meta/Instagram OAuth exists; the export pack is the manual path.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.client_brain.models import (
    ClientProfile,
    ClientType,
    CreatorItem,
    CreatorItemKind,
    CreatorItemStatus,
)
from omnexa.domains.client_brain.schemas import (
    CalendarRequest,
    CreatorItemPatchRequest,
    MetricsRequest,
    ProfileUpsertRequest,
    _as_bool,
    _as_list,
    _as_text,
)

CREATOR_FIELD_KEYS = (
    "content_type",
    "posting_capacity",
    "face_on_camera",
    "liked_creators",
    "avoid_topics",
)

# field -> discovery question asked while the field is missing.
QUESTIONS: dict[str, str] = {
    "name": "What is the name of the business or creator?",
    "client_type": "Is this a business, an Instagram creator, or something else?",
    "niche": "What niche or topic is this about?",
    "audience": "Who is the audience — who exactly should this reach?",
    "offer": "What is being offered or sold (product, service, or content promise)?",
    "language": "Which language should content be in?",
    "goals": "What is the main goal (followers, leads, sales, bookings…)?",
    "channels": "Which channels will be used (Instagram, YouTube, WhatsApp…)?",
    "online_presence": "What is the website or Instagram handle?",
    "constraints": "What must be avoided — topics, claims, words, or limits?",
    "confirmed": "Please review this profile and confirm it is correct.",
    "content_type": "What content do you post (reels, carousels, stories, live…)?",
    "posting_capacity": "How often can you realistically post?",
    "face_on_camera": "Are you comfortable showing your face on camera?",
    "liked_creators": "Which creators do you like or want to be like?",
    "avoid_topics": "Which topics should never appear in your content?",
}

BASE_REQUIRED = (
    "name",
    "client_type",
    "niche",
    "audience",
    "offer",
    "language",
    "goals",
    "channels",
    "online_presence",
    "constraints",
    "confirmed",
)
CREATOR_REQUIRED = CREATOR_FIELD_KEYS

MIN_STRATEGY_COMPLETENESS = 40

CONTEXT_INSTRUCTION = (
    "Understanding first: do not invent facts about this client. "
    "Use only confirmed_facts; treat unconfirmed_facts as unverified, "
    "and ask the missing_questions instead of guessing. Respect "
    "constraints and avoid_topics in everything you draft."
)


class ClientBrainError(Exception):
    """Domain error carrying an HTTP status and a stable code."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        **extra: Any,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.extra = extra

    def as_detail(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "detail": self.message, **self.extra}


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def gate_for(completeness: int) -> str:
    if completeness < 40:
        return "discovery"
    if completeness < 70:
        return "draft_only"
    if completeness < 90:
        return "strategy_with_approval"
    return "full"


def required_fields(profile: ClientProfile | None) -> tuple[str, ...]:
    if profile is not None and profile.client_type == ClientType.INSTAGRAM_CREATOR.value:
        return BASE_REQUIRED + CREATOR_REQUIRED
    return BASE_REQUIRED


def _field_value(profile: ClientProfile, field: str) -> Any:
    if field == "online_presence":
        return profile.instagram_handle or profile.website
    if field in CREATOR_FIELD_KEYS:
        return (profile.creator_fields or {}).get(field)
    return getattr(profile, field, None)


def _is_filled(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return len(value) > 0
    return True


def missing_fields(profile: ClientProfile | None) -> list[str]:
    if profile is None:
        return list(BASE_REQUIRED)
    missing = []
    for field in required_fields(profile):
        value = _field_value(profile, field)
        # face_on_camera=False is a real answer, not a missing one.
        filled = value is not None if field == "face_on_camera" else _is_filled(value)
        if not filled:
            missing.append(field)
    return missing


def completeness_of(profile: ClientProfile | None) -> int:
    if profile is None:
        return 0
    required = required_fields(profile)
    filled = len(required) - len(missing_fields(profile))
    return round(filled * 100 / len(required))


def missing_questions(profile: ClientProfile | None) -> list[dict[str, str]]:
    return [{"field": f, "question": QUESTIONS[f]} for f in missing_fields(profile)]


def profile_to_dict(profile: ClientProfile) -> dict[str, Any]:
    creator = dict(profile.creator_fields or {})
    return {
        "id": profile.id,
        "organization_id": profile.organization_id,
        "client_type": profile.client_type,
        "name": profile.name,
        "niche": profile.niche,
        "audience": profile.audience,
        "offer": profile.offer,
        "language": profile.language,
        "goals": profile.goals,
        "channels": list(profile.channels or []),
        "website": profile.website,
        "instagram_handle": profile.instagram_handle,
        "constraints": profile.constraints,
        "confirmed": bool(profile.confirmed),
        "creator_fields": creator,
        "content_type": creator.get("content_type"),
        "posting_capacity": creator.get("posting_capacity"),
        "face_on_camera": creator.get("face_on_camera"),
        "liked_creators": list(creator.get("liked_creators") or []),
        "avoid_topics": list(creator.get("avoid_topics") or []),
        "created_at": profile.created_at,
        "updated_at": profile.updated_at,
    }


def item_to_dict(item: CreatorItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "kind": item.kind,
        "title": item.title,
        "body": dict(item.body or {}),
        "status": item.status,
        "scheduled_date": item.scheduled_date,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def brain_state(profile: ClientProfile | None) -> dict[str, Any]:
    completeness = completeness_of(profile)
    return {
        "profile": profile_to_dict(profile) if profile is not None else None,
        "completeness": completeness,
        "gate": gate_for(completeness),
        "missing": missing_fields(profile),
        "missing_questions": missing_questions(profile),
    }


def _facts(profile: ClientProfile) -> dict[str, Any]:
    facts: dict[str, Any] = {}
    data = profile_to_dict(profile)
    for key in (
        "client_type",
        "name",
        "niche",
        "audience",
        "offer",
        "language",
        "goals",
        "channels",
        "website",
        "instagram_handle",
        "constraints",
        *CREATOR_FIELD_KEYS,
    ):
        value = data.get(key)
        if value is not None and value != [] and value != "":
            facts[key] = value
    return facts


class ClientBrainService:
    """Org-scoped Client Brain + Instagram creator artefacts.

    Data access is isolated in ``_fetch_*``/``_save*`` so the business
    rules stay testable; every query filters by organisation first.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # -- data access ---------------------------------------------------
    async def _fetch_profile(self, organization_id: UUID) -> ClientProfile | None:
        result = await self.session.execute(
            select(ClientProfile).where(ClientProfile.organization_id == organization_id)
        )
        return result.scalar_one_or_none()

    async def _fetch_items(
        self, organization_id: UUID, kind: str | None = None
    ) -> list[CreatorItem]:
        stmt = select(CreatorItem).where(CreatorItem.organization_id == organization_id)
        if kind:
            stmt = stmt.where(CreatorItem.kind == kind)
        stmt = stmt.order_by(CreatorItem.created_at, CreatorItem.scheduled_date)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def _fetch_item(self, organization_id: UUID, item_id: UUID) -> CreatorItem | None:
        result = await self.session.execute(
            select(CreatorItem).where(
                CreatorItem.organization_id == organization_id,
                CreatorItem.id == item_id,
            )
        )
        return result.scalar_one_or_none()

    async def _save(self, obj: Any) -> Any:
        self.session.add(obj)
        await self.session.flush()
        await self.session.refresh(obj)
        return obj

    async def _save_all(self, objs: list[Any]) -> list[Any]:
        for obj in objs:
            self.session.add(obj)
        await self.session.flush()
        for obj in objs:
            await self.session.refresh(obj)
        return objs

    # -- profile ---------------------------------------------------------
    async def get_state(self, organization_id: UUID) -> dict[str, Any]:
        return brain_state(await self._fetch_profile(organization_id))

    async def upsert_profile(
        self, organization_id: UUID, data: ProfileUpsertRequest
    ) -> dict[str, Any]:
        profile = await self._fetch_profile(organization_id)
        now = _utcnow()
        if profile is None:
            profile = ClientProfile(
                organization_id=organization_id,
                channels=[],
                creator_fields={},
                confirmed=False,
                created_at=now,
                updated_at=now,
            )
        updates = data.model_dump(exclude_unset=True)
        creator = dict(profile.creator_fields or {})
        nested = updates.pop("creator_fields", None) or {}
        for key in CREATOR_FIELD_KEYS:
            if key in nested:
                creator[key] = self._normalize_creator_value(key, nested[key])
            if key in updates:
                creator[key] = self._normalize_creator_value(key, updates.pop(key))
        # Drop creator keys explicitly cleared to None/empty.
        profile.creator_fields = {k: v for k, v in creator.items() if v is not None and v != []}
        for field, value in updates.items():
            if field == "client_type" and value is not None:
                value = value.value if hasattr(value, "value") else value
            if field == "channels" and value is None:
                value = []
            if field == "confirmed" and value is None:
                value = False
            setattr(profile, field, value)
        profile.updated_at = now
        await self._save(profile)
        return brain_state(profile)

    @staticmethod
    def _normalize_creator_value(key: str, value: Any) -> Any:
        if key in ("liked_creators", "avoid_topics"):
            return _as_list(value)
        if key == "face_on_camera":
            return _as_bool(value)
        return _as_text(value)

    async def context_pack(self, organization_id: UUID) -> dict[str, Any]:
        profile = await self._fetch_profile(organization_id)
        completeness = completeness_of(profile)
        facts = _facts(profile) if profile is not None else {}
        confirmed = bool(profile and profile.confirmed)
        return {
            "completeness": completeness,
            "gate": gate_for(completeness),
            "confirmed_facts": facts if confirmed else {},
            "unconfirmed_facts": {} if confirmed else facts,
            "missing": missing_fields(profile),
            "missing_questions": missing_questions(profile),
            "instruction": CONTEXT_INSTRUCTION,
        }

    # -- creator generation (deterministic template, labelled) ----------
    async def _require_strategy_gate(self, organization_id: UUID) -> ClientProfile:
        profile = await self._fetch_profile(organization_id)
        completeness = completeness_of(profile)
        if profile is None or completeness < MIN_STRATEGY_COMPLETENESS:
            raise ClientBrainError(
                422,
                "client_brain.incomplete_profile",
                "Client Brain is not complete enough yet — answer the "
                "missing questions first so nothing is invented.",
                completeness=completeness,
                gate=gate_for(completeness),
                missing=missing_fields(profile),
                missing_questions=missing_questions(profile),
            )
        return profile

    @staticmethod
    def _guardrails(profile: ClientProfile) -> list[str]:
        guardrails = []
        if profile.constraints:
            guardrails.append(profile.constraints)
        avoid = (profile.creator_fields or {}).get("avoid_topics") or []
        guardrails.extend(f"Avoid topic: {topic}" for topic in avoid)
        return guardrails

    def _pillar_specs(self, profile: ClientProfile) -> list[tuple[str, str]]:
        niche = profile.niche or "your niche"
        audience = profile.audience or "your audience"
        offer = profile.offer or "what you offer"
        return [
            (
                f"{niche} basics for {audience}",
                f"Teach one useful {niche} idea at a time, in simple words "
                f"{audience} can act on today.",
            ),
            (
                f"Mistakes and myths in {niche}",
                f"Call out common mistakes {audience} make in {niche} and show the correct way.",
            ),
            (
                f"Behind the scenes: {offer}",
                f"Show the real process behind {offer} so {audience} "
                "trusts the work, not just the claim.",
            ),
            (
                "Questions, proof and community",
                "Answer real audience questions and share honest proof or "
                "progress; never invent results.",
            ),
        ]

    def _hook_specs(self, profile: ClientProfile) -> list[str]:
        niche = profile.niche or "this"
        audience = profile.audience or "you"
        offer = profile.offer or "this"
        return [
            f"If you are {audience}, stop doing this in {niche}.",
            f"3 things nobody tells {audience} about {niche}.",
            f"I tried {offer} so you don't have to guess — here is what happened.",
            f"The biggest {niche} mistake I see every week.",
            f"Watch this before you spend money on {niche}.",
            f"One small {niche} change that makes a real difference.",
        ]

    async def create_strategy(self, organization_id: UUID) -> dict[str, Any]:
        profile = await self._require_strategy_gate(organization_id)
        creator = profile.creator_fields or {}
        now = _utcnow()
        based_on = {
            k: v
            for k, v in {
                "niche": profile.niche,
                "audience": profile.audience,
                "offer": profile.offer,
                "goals": profile.goals,
                "language": profile.language,
                "content_type": creator.get("content_type"),
            }.items()
            if v
        }
        items: list[CreatorItem] = []
        for title, description in self._pillar_specs(profile):
            items.append(
                CreatorItem(
                    organization_id=organization_id,
                    kind=CreatorItemKind.PILLAR.value,
                    title=title,
                    body={
                        "source": "template",
                        "description": description,
                        "based_on": based_on,
                        "guardrails": self._guardrails(profile),
                    },
                    status=CreatorItemStatus.DRAFT.value,
                    created_at=now,
                    updated_at=now,
                )
            )
        for hook in self._hook_specs(profile):
            items.append(
                CreatorItem(
                    organization_id=organization_id,
                    kind=CreatorItemKind.HOOK.value,
                    title=hook,
                    body={
                        "source": "template",
                        "hook": hook,
                        "format": creator.get("content_type") or "reel",
                        "language": profile.language,
                        "based_on": based_on,
                        "guardrails": self._guardrails(profile),
                    },
                    status=CreatorItemStatus.DRAFT.value,
                    created_at=now,
                    updated_at=now,
                )
            )
        await self._save_all(items)
        completeness = completeness_of(profile)
        return {
            "items": [item_to_dict(i) for i in items],
            "source": "template",
            "completeness": completeness,
            "gate": gate_for(completeness),
        }

    async def create_calendar(self, organization_id: UUID, data: CalendarRequest) -> dict[str, Any]:
        profile = await self._require_strategy_gate(organization_id)
        existing_pillars = [
            i
            for i in await self._fetch_items(organization_id, CreatorItemKind.PILLAR.value)
            if i.status != CreatorItemStatus.REJECTED.value
        ]
        pillar_titles = [i.title for i in existing_pillars] or [
            title for title, _ in self._pillar_specs(profile)
        ]
        hooks = self._hook_specs(profile)
        creator = profile.creator_fields or {}
        now = _utcnow()
        start: date = datetime.now(UTC).date() + timedelta(days=1)
        items: list[CreatorItem] = []
        for offset in range(data.days):
            pillar = pillar_titles[offset % len(pillar_titles)]
            hook = hooks[offset % len(hooks)]
            scheduled = start + timedelta(days=offset)
            items.append(
                CreatorItem(
                    organization_id=organization_id,
                    kind=CreatorItemKind.CALENDAR.value,
                    title=f"{scheduled.isoformat()}: {hook}",
                    body={
                        "source": "template",
                        "pillar": pillar,
                        "hook": hook,
                        "format": creator.get("content_type") or "reel",
                        "language": profile.language,
                        "caption_outline": (
                            f"Hook: {hook} Then one useful point about "
                            f"{profile.niche or 'your niche'} for "
                            f"{profile.audience or 'your audience'}, ending "
                            f"with the goal: {profile.goals or 'engage honestly'}."
                        ),
                        "posting_capacity": creator.get("posting_capacity"),
                        "guardrails": self._guardrails(profile),
                    },
                    status=CreatorItemStatus.DRAFT.value,
                    scheduled_date=scheduled,
                    created_at=now,
                    updated_at=now,
                )
            )
        await self._save_all(items)
        completeness = completeness_of(profile)
        return {
            "items": [item_to_dict(i) for i in items],
            "source": "template",
            "completeness": completeness,
            "gate": gate_for(completeness),
        }

    # -- items -----------------------------------------------------------
    async def list_items(self, organization_id: UUID, kind: str | None = None) -> dict[str, Any]:
        items = await self._fetch_items(organization_id, kind)
        return {"items": [item_to_dict(i) for i in items]}

    async def patch_item(
        self, organization_id: UUID, item_id: UUID, data: CreatorItemPatchRequest
    ) -> dict[str, Any]:
        item = await self._fetch_item(organization_id, item_id)
        if item is None:
            raise ClientBrainError(404, "creator_item.not_found", "Creator item not found.")
        updates = data.model_dump(exclude_unset=True)
        if "status" in updates and updates["status"] is not None:
            item.status = updates["status"].value
        if updates.get("title"):
            item.title = updates["title"]
        if "body" in updates and updates["body"] is not None:
            body = updates["body"]
            item.body = {"text": body} if isinstance(body, str) else dict(body)
        if "scheduled_date" in updates:
            item.scheduled_date = updates["scheduled_date"]
        item.updated_at = _utcnow()
        await self._save(item)
        return item_to_dict(item)

    async def export_pack(self, organization_id: UUID) -> dict[str, Any]:
        profile = await self._fetch_profile(organization_id)
        items = await self._fetch_items(organization_id)
        lines: list[str] = ["OMNEXA CLIENT BRAIN — COPY PACK", ""]
        if profile is not None:
            lines.append(
                f"Client: {profile.name or '(unnamed)'} ({profile.client_type or 'type not set'})"
            )
            for label, value in (
                ("Niche", profile.niche),
                ("Audience", profile.audience),
                ("Offer", profile.offer),
                ("Language", profile.language),
                ("Goals", profile.goals),
                ("Instagram", profile.instagram_handle),
                ("Constraints", profile.constraints),
            ):
                if value:
                    lines.append(f"{label}: {value}")
            lines.append(
                f"Completeness: {completeness_of(profile)}% "
                f"(gate: {gate_for(completeness_of(profile))})"
            )
            lines.append("")
        headings = {
            CreatorItemKind.PILLAR.value: "CONTENT PILLARS",
            CreatorItemKind.HOOK.value: "HOOKS",
            CreatorItemKind.CALENDAR.value: "CALENDAR",
            CreatorItemKind.METRIC.value: "METRICS",
            CreatorItemKind.LEARNING.value: "LEARNINGS",
        }
        for kind, heading in headings.items():
            group = [i for i in items if i.kind == kind]
            if not group:
                continue
            lines.append(heading)
            for item in group:
                when = f" [{item.scheduled_date.isoformat()}]" if item.scheduled_date else ""
                lines.append(f"- ({item.status}){when} {item.title}")
                body = item.body or {}
                for key in ("description", "hook", "caption_outline", "learning", "text"):
                    if body.get(key) and body[key] != item.title:
                        lines.append(f"    {body[key]}")
            lines.append("")
        if not items:
            lines.append("No creator items yet. Generate a strategy first.")
        return {"text": "\n".join(lines).strip() + "\n", "items": [item_to_dict(i) for i in items]}

    # -- metrics & learning ---------------------------------------------
    async def record_metrics(self, organization_id: UUID, data: MetricsRequest) -> dict[str, Any]:
        linked: CreatorItem | None = None
        if data.item_id is not None:
            linked = await self._fetch_item(organization_id, data.item_id)
            if linked is None:
                raise ClientBrainError(404, "creator_item.not_found", "Creator item not found.")
        engagement = data.likes + data.comments + data.saves + data.shares
        rate = round(engagement * 100 / data.views, 2) if data.views else None
        signals: list[str] = []
        if data.views and data.saves >= max(1, data.views // 50):
            signals.append("High saves: this topic is save-worthy — make a part 2 or checklist.")
        if data.views and data.shares >= max(1, data.views // 100):
            signals.append("High shares: people send this to others — repeat this angle.")
        if data.comments >= 10:
            signals.append("Many comments: answer the top question in the next post.")
        if rate is not None and rate < 1:
            signals.append("Low engagement rate: change the hook in the first 2 seconds.")
        if not signals:
            signals.append(
                "Baseline recorded. Compare the next post against these numbers "
                "before changing strategy."
            )
        learning_text = " ".join(signals)
        if data.note:
            learning_text = f"{learning_text} Note: {data.note}"
        now = _utcnow()
        label = linked.title if linked else "Untitled post"
        metric = CreatorItem(
            organization_id=organization_id,
            kind=CreatorItemKind.METRIC.value,
            title=f"Metrics: {label}",
            body={
                "source": "manual",
                "item_id": str(data.item_id) if data.item_id else None,
                "views": data.views,
                "likes": data.likes,
                "comments": data.comments,
                "saves": data.saves,
                "shares": data.shares,
                "engagement": engagement,
                "engagement_rate_percent": rate,
                "note": data.note,
            },
            status=CreatorItemStatus.APPROVED.value,
            created_at=now,
            updated_at=now,
        )
        # Learning is stored as its own item; profile constraints stay
        # exactly what the user stated and are never auto-edited.
        learning = CreatorItem(
            organization_id=organization_id,
            kind=CreatorItemKind.LEARNING.value,
            title=f"Learning: {label}",
            body={
                "source": "template",
                "learning": learning_text,
                "signals": signals,
                "item_id": str(data.item_id) if data.item_id else None,
                "engagement_rate_percent": rate,
            },
            status=CreatorItemStatus.DRAFT.value,
            created_at=now,
            updated_at=now,
        )
        await self._save_all([metric, learning])
        return {
            "metric": item_to_dict(metric),
            "learning": item_to_dict(learning),
            "items": [item_to_dict(metric), item_to_dict(learning)],
        }

    # -- publish (honestly blocked) --------------------------------------
    async def publish(self, organization_id: UUID, item_id: UUID) -> dict[str, Any]:
        item = await self._fetch_item(organization_id, item_id)
        if item is None:
            raise ClientBrainError(404, "creator_item.not_found", "Creator item not found.")
        raise ClientBrainError(
            409,
            "meta_oauth_required",
            "Publishing is blocked: Meta/Instagram OAuth is not connected, "
            "so OMNEXA cannot post for you yet. Use the export copy pack "
            "and post manually.",
            item_id=str(item_id),
            export_path="/api/v1/client-brain/creator/export",
        )

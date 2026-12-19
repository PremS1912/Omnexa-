"""Per-organization AI gateway quota (fault review H5).

Basic accounting: estimated tokens are charged to the organization
before the provider call against a daily budget
(``AI_GATEWAY_ORG_DAILY_TOKEN_QUOTA``). This is intentionally simple
and in-memory per API process — it bounds runaway spend by one tenant
but is not shared across replicas and resets on restart. A shared
(DB/Redis) counter is the follow-up if multi-replica accounting is
needed; the charge/check interface here is the seam for it.
"""

import threading
from datetime import UTC, datetime
from uuid import UUID


class OrgQuotaExceeded(Exception):
    """The organization's daily AI token quota is exhausted."""


class OrgTokenQuota:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._usage: dict[tuple[UUID, str], int] = {}

    def charge(self, organization_id: UUID, tokens: int, daily_limit: int) -> int:
        """Charge ``tokens``; raise OrgQuotaExceeded if over the limit.

        Returns the organization's usage for today after charging.
        ``daily_limit <= 0`` disables the quota (still accounted).
        """
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        key = (organization_id, day)
        with self._lock:
            # Drop stale days so the dict stays bounded by org count.
            for stale in [k for k in self._usage if k[1] != day]:
                del self._usage[stale]
            used = self._usage.get(key, 0)
            if daily_limit > 0 and used + tokens > daily_limit:
                raise OrgQuotaExceeded(
                    f"Organization daily AI token quota exceeded "
                    f"({used}/{daily_limit} estimated tokens used today)"
                )
            self._usage[key] = used + tokens
            return used + tokens

    def usage_today(self, organization_id: UUID) -> int:
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        with self._lock:
            return self._usage.get((organization_id, day), 0)

    def reset(self) -> None:
        with self._lock:
            self._usage.clear()


org_token_quota = OrgTokenQuota()

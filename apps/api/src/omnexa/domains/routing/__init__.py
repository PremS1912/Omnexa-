"""Model Routing domain public interface (Phase 25)."""

from omnexa.domains.routing.exceptions import (
    NoEligibleModelError,
    PrivacyViolationError,
    RoutingError,
    RoutingPolicyAlreadyExists,
    RoutingPolicyNotFound,
    RoutingRuleNotFound,
)
from omnexa.domains.routing.models import (
    ModelRoutingPolicyModel,
    RoutingAuditRecordModel,
    RoutingRuleModel,
)
from omnexa.domains.routing.schemas import (
    ModelRoutingPolicyCreate,
    ModelRoutingPolicyListResponse,
    ModelRoutingPolicyRead,
    ModelRoutingPolicyUpdate,
    RoutingAuditRecordListResponse,
    RoutingAuditRecordRead,
    RoutingDecisionRequest,
    RoutingDecisionResponse,
    RoutingRuleCreate,
    RoutingRuleRead,
    RoutingRuleUpdate,
)
from omnexa.domains.routing.service import RoutingService

__all__ = [
    "RoutingError",
    "RoutingPolicyNotFound",
    "RoutingPolicyAlreadyExists",
    "RoutingRuleNotFound",
    "PrivacyViolationError",
    "NoEligibleModelError",
    "ModelRoutingPolicyModel",
    "RoutingRuleModel",
    "RoutingAuditRecordModel",
    "ModelRoutingPolicyCreate",
    "ModelRoutingPolicyUpdate",
    "ModelRoutingPolicyRead",
    "ModelRoutingPolicyListResponse",
    "RoutingRuleCreate",
    "RoutingRuleUpdate",
    "RoutingRuleRead",
    "RoutingDecisionRequest",
    "RoutingDecisionResponse",
    "RoutingAuditRecordRead",
    "RoutingAuditRecordListResponse",
    "RoutingService",
]

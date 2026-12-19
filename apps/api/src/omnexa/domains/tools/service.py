"""Tools domain service."""

from __future__ import annotations

import ast
import math
from typing import TYPE_CHECKING, Any
from uuid import UUID

import jsonschema
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.core.config import settings

if TYPE_CHECKING:
    # Type-only: a runtime import here closes an import cycle
    # (ai_gateway.service -> models -> db -> agents -> tools).
    from omnexa.domains.ai_gateway.service import GatewayService
from omnexa.domains.auth.models import OrganizationMembership
from omnexa.domains.auth.roles import require_org_admin
from omnexa.domains.tools.exceptions import (
    ToolAlreadyExists,
    ToolApprovalRequired,
    ToolError,
    ToolNotEnabled,
    ToolNotFound,
    ToolNotImplemented,
    ToolNotRegistered,
    ToolPermissionDenied,
    ToolRequiresBrowserSession,
    ToolRequiresSandbox,
    ToolValidationFailed,
)
from omnexa.domains.tools.models import (
    Tool,
    ToolExecution,
)
from omnexa.domains.tools.repository import ToolRepository
from omnexa.domains.tools.schemas import ExecuteToolRequest, ExecuteToolResponse

TOOL_PAYLOAD_MAX = 1024 * 1024
TOOL_OUTPUT_MAX = 1024 * 1024

_DEFAULT_TOOL_TIMEOUTS = {
    "calc.evaluate": 10,
    "db.query_read": 30,
}

# Organization role hierarchy (same ordering as
# OrganizationService.check_permission).
_ROLE_RANK = {"member": 1, "admin": 2, "owner": 3}

# calc.evaluate resource limits: expressions are evaluated with an AST
# walker (never eval) and every intermediate result is bounded, so
# inputs like 9**9**9 are rejected before any huge integer is built.
_CALC_MAX_EXPRESSION_CHARS = 1000
_CALC_MAX_NODES = 100
_CALC_MAX_LITERAL_DIGITS = 30
_CALC_MAX_ABS_EXPONENT = 100
_CALC_MAX_RESULT_BITS = 4096
_CALC_MAX_ABS_RESULT = 10**1000


class ToolsService:
    def __init__(
        self,
        session: AsyncSession,
        actor_user: Any,
        repo: ToolRepository,
        gateway: GatewayService | None = None,
    ):
        self.session = session
        self.actor_user = actor_user
        self.repo = repo
        self.gateway = gateway

    async def _require_admin_for_privileged(
        self, organization_id: UUID, data: Any, *, update: bool = False
    ) -> None:
        fields: set[str] = getattr(data, "model_fields_set", set())
        privileged = (
            bool(fields & {"required_permission", "is_destructive"})
            if update
            else getattr(data, "required_permission", None) is not None
            or bool(getattr(data, "is_destructive", False))
        )
        if privileged:
            actor_id = getattr(self.actor_user, "id", None)
            await require_org_admin(self.session, organization_id, actor_id)

    async def create_tool(self, organization_id: UUID, data: Any) -> Tool:
        await self._require_admin_for_privileged(organization_id, data)
        existing = await self.repo.get_by_name(organization_id, data.name)
        if existing is not None:
            raise ToolAlreadyExists()
        tool = Tool(
            organization_id=organization_id,
            name=data.name,
            display_name=data.display_name,
            description=data.description,
            input_schema=data.input_schema,
            output_schema=data.output_schema,
            tool_category=data.tool_category,
            required_permission=data.required_permission,
            is_destructive=data.is_destructive,
            is_external=data.is_external,
            is_enabled=data.is_enabled,
        )
        return await self.repo.create(tool)

    async def get_tool(self, organization_id: UUID, tool_id: UUID) -> Tool | None:
        return await self.repo.get_by_id(organization_id, tool_id)

    async def list_tools(
        self, organization_id: UUID, *, limit: int = 20, cursor: str | None = None
    ) -> list[Tool]:
        return await self.repo.list_tools(organization_id, limit=limit, cursor=cursor)

    async def update_tool(self, organization_id: UUID, tool_id: UUID, data: Any) -> Tool | None:
        tool = await self.repo.get_by_id(organization_id, tool_id)
        if tool is None:
            return None
        await self._require_admin_for_privileged(organization_id, data, update=True)
        for field in [
            "display_name",
            "description",
            "input_schema",
            "output_schema",
            "tool_category",
            "required_permission",
            "is_destructive",
            "is_external",
            "is_enabled",
        ]:
            if hasattr(data, field):
                value = getattr(data, field)
                if value is not None:
                    setattr(tool, field, value)
        return await self.repo.update(tool)

    async def execute_tool(
        self,
        organization_id: UUID,
        request: ExecuteToolRequest,
    ) -> ExecuteToolResponse:
        tool = await self._get_registered_tool(organization_id, request.tool_name)
        await self._check_enabled(tool)
        self._validate_input(tool, request.arguments or {})
        await self._check_permission(tool)
        await self._check_approval(tool, request.arguments or {})
        result = await self._execute(tool, request.arguments or {})
        validated = self._validate_output(tool, result)
        truncated, is_truncated = self._truncate(validated)
        await self._record_audit(tool, None, request.arguments or {}, "ok", truncated)
        return ExecuteToolResponse(
            status="ok",
            content=truncated,
            summary=f"Tool {tool.name} executed successfully",
            truncated=is_truncated,
            metadata={"tool_name": tool.name},
        )

    async def _get_registered_tool(self, org_id: UUID, name: str) -> Tool:
        tool = await self.repo.get_by_name(org_id, name)
        if tool is None:
            raise ToolNotRegistered(name=name)
        return tool

    async def _check_enabled(self, tool: Tool) -> None:
        if not tool.is_enabled:
            raise ToolNotEnabled(name=tool.name)

    def _validate_input(self, tool: Tool, arguments: dict[str, Any]) -> None:
        schema = tool.input_schema
        if schema is None:
            return
        try:
            jsonschema.validate(arguments, schema)
        except jsonschema.ValidationError as exc:
            raise ToolValidationFailed(message=f"Input validation failed: {exc.message}") from exc

    def _validate_output(self, tool: Tool, result: Any) -> dict[str, Any]:
        schema = tool.output_schema
        if schema is None:
            if isinstance(result, dict):
                return result
            return {"result": result}
        if isinstance(result, dict):
            try:
                jsonschema.validate(result, schema)
            except jsonschema.ValidationError as exc:
                raise ToolError(
                    code="tool.output_invalid",
                    message=f"Output validation failed: {exc.message}",
                ) from exc
            return result
        return {"result": str(result)}

    def _truncate(self, data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        import json as json_mod

        serialized = json_mod.dumps(data, default=str)
        size = len(serialized.encode())
        if size > TOOL_OUTPUT_MAX:
            # Never json.loads a sliced document (invalid JSON crash);
            # return a bounded truncation envelope instead.
            return (
                {
                    "truncated": True,
                    "original_bytes": size,
                    "preview": serialized[:4096],
                },
                True,
            )
        return data, False

    async def _check_permission(self, tool: Tool) -> None:
        """Authorize the actor for *tool* from existing role/scope models.

        - The actor must hold a membership in the tool's organization
          (tenant scope); a token for another org never executes here.
        - ``required_permission`` may name a minimum role
          (``member``/``admin``/``owner`` or ``role:admin``) or a scope
          string. Known read/execute scopes need ``member``;
          admin/approve/write/delete/destructive/external scopes and
          unknown scopes need ``admin`` (fail closed for members);
          ``platform.admin`` needs the platform-admin allowlist.
        - Destructive/external tools additionally need ``admin`` here
          and still go through ``_check_approval`` afterwards.
        - Internal callers with no actor (workflow engine) may run
          only tools with no required permission that are neither
          destructive nor external.
        """
        required = (tool.required_permission or "").strip().lower()
        needs_admin = tool.is_destructive or tool.is_external

        if self.actor_user is None:
            if required or needs_admin:
                raise ToolPermissionDenied(name=tool.name)
            return

        membership = await self.session.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.user_id == self.actor_user.id,
                OrganizationMembership.organization_id == tool.organization_id,
            )
        )
        record = membership.scalar_one_or_none()
        if record is None:
            raise ToolPermissionDenied(name=tool.name)
        rank = _ROLE_RANK.get(str(record.role).lower(), 0)
        if rank == 0:
            raise ToolPermissionDenied(name=tool.name)

        minimum = _ROLE_RANK["admin"] if needs_admin else _ROLE_RANK["member"]
        if required:
            if required == "platform.admin":
                email = str(getattr(self.actor_user, "email", "") or "")
                if not settings.is_platform_admin(email):
                    raise ToolPermissionDenied(name=tool.name)
                return
            role_name = required.removeprefix("role:")
            if role_name in _ROLE_RANK:
                minimum = max(minimum, _ROLE_RANK[role_name])
            elif required in (
                "tools.execute",
                "tools.read",
                "calc.evaluate",
                "db.query_read",
            ) or required.endswith((".read", ".execute", ".view")):
                minimum = max(minimum, _ROLE_RANK["member"])
            else:
                # admin/approve/write/delete/... and unknown scopes.
                minimum = max(minimum, _ROLE_RANK["admin"])
        if rank < minimum:
            raise ToolPermissionDenied(name=tool.name)

    async def _check_approval(self, tool: Tool, arguments: dict[str, Any]) -> None:
        if tool.is_destructive or tool.is_external:
            raise ToolApprovalRequired(message=f"Approval required for {tool.name}.")

    async def _execute(self, tool: Tool, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool.name == "calc.evaluate":
            return await self._execute_calc(arguments)
        if tool.name == "db.query_read":
            return await self._execute_db_read(arguments)
        if tool.name.startswith("browser."):
            # Browser actions need an allowlisted session + approval flow;
            # they never execute through the generic tool path (ADR-0022).
            raise ToolRequiresBrowserSession()
        if tool.name == "code.run_python":
            raise ToolRequiresSandbox()
        raise ToolNotRegistered(name=tool.name)

    async def _execute_calc(self, arguments: dict[str, Any]) -> dict[str, Any]:
        expression = arguments.get("expression", "")
        if not isinstance(expression, str):
            raise ToolValidationFailed(message="expression must be a string")
        if len(expression) > _CALC_MAX_EXPRESSION_CHARS:
            raise ToolValidationFailed(message="expression too long")
        allowed = set("0123456789+-*/%.() ")
        if not expression.strip() or not all(c in allowed for c in expression):
            raise ToolValidationFailed(message="expression contains invalid characters")
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            raise ToolValidationFailed(message=f"invalid expression: {exc.msg}") from exc
        if sum(1 for _ in ast.walk(tree)) > _CALC_MAX_NODES:
            raise ToolValidationFailed(message="expression too complex")
        try:
            result = self._eval_calc_node(tree.body)
        except ToolValidationFailed:
            raise
        except (ArithmeticError, ValueError) as exc:
            raise ToolError(code="tool.eval_error", message=str(exc)) from exc
        return {"result": result}

    def _eval_calc_node(self, node: ast.AST) -> int | float:
        """Evaluate one arithmetic AST node with bounded intermediates."""
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ToolValidationFailed(message="only numeric literals are allowed")
            if isinstance(node.value, int) and len(str(abs(node.value))) > (
                _CALC_MAX_LITERAL_DIGITS
            ):
                raise ToolValidationFailed(message="numeric literal too large")
            return self._check_calc_result(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = self._eval_calc_node(node.operand)
            return self._check_calc_result(+value if isinstance(node.op, ast.UAdd) else -value)
        if isinstance(node, ast.BinOp) and isinstance(
            node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
        ):
            left = self._eval_calc_node(node.left)
            right = self._eval_calc_node(node.right)
            if isinstance(node.op, ast.Pow):
                self._check_calc_power(left, right)
                result: int | float = left**right
            elif isinstance(node.op, ast.Mult):
                self._check_calc_magnitude(left, right)
                result = left * right
            elif isinstance(node.op, ast.Add):
                result = left + right
            elif isinstance(node.op, ast.Sub):
                result = left - right
            elif isinstance(node.op, ast.Div):
                result = left / right
            elif isinstance(node.op, ast.FloorDiv):
                result = left // right
            else:
                result = left % right
            return self._check_calc_result(result)
        raise ToolValidationFailed(message="expression contains unsupported syntax")

    @staticmethod
    def _check_calc_result(value: int | float) -> int | float:
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ToolValidationFailed(message="result is not finite")
            return value
        if value.bit_length() > _CALC_MAX_RESULT_BITS or abs(value) > _CALC_MAX_ABS_RESULT:
            raise ToolValidationFailed(message="result too large")
        return value

    @staticmethod
    def _check_calc_power(base: int | float, exponent: int | float) -> None:
        if abs(exponent) > _CALC_MAX_ABS_EXPONENT:
            raise ToolValidationFailed(message="exponent too large")
        if base != 0 and exponent > 0:
            # Estimate decimal digits before computing anything huge.
            digits = exponent * math.log10(abs(base)) if abs(base) > 1 else 0.0
            if digits > 1000:
                raise ToolValidationFailed(message="result too large")

    @staticmethod
    def _check_calc_magnitude(left: int | float, right: int | float) -> None:
        if isinstance(left, int) and isinstance(right, int):
            if left.bit_length() + right.bit_length() > _CALC_MAX_RESULT_BITS:
                raise ToolValidationFailed(message="result too large")

    async def _execute_db_read(self, arguments: dict[str, Any]) -> dict[str, Any]:
        # No scoped read implementation exists. Returning empty data as
        # success would fabricate a result; fail honestly instead.
        raise ToolNotImplemented(
            message=(
                "db.query_read is not implemented: no tenant-scoped read "
                "path exists yet, so it cannot return data."
            )
        )

    async def _record_audit(
        self,
        tool: Tool,
        agent_id: UUID | None,
        arguments: dict[str, Any],
        status: str,
        output: dict[str, Any],
    ) -> None:
        execution = ToolExecution(
            organization_id=tool.organization_id,
            tool_id=tool.id,
            agent_id=agent_id,
            actor_user_id=self.actor_user.id if self.actor_user else None,
            input_arguments=arguments,
            status=status,
            output_content=output,
            duration_ms=0,
        )
        await self.repo.create_execution(execution)

    async def execute_tool_for_agent(
        self,
        organization_id: UUID,
        tool_id: UUID,
        agent_id: UUID,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        tool = await self.repo.get_by_id(organization_id, tool_id)
        if tool is None:
            raise ToolNotFound(name=str(tool_id))
        await self._check_enabled(tool)
        self._validate_input(tool, arguments)
        await self._check_permission(tool)
        await self._check_approval(tool, arguments)
        result = await self._execute(tool, arguments)
        validated = self._validate_output(tool, result)
        await self._record_audit(tool, agent_id, arguments, "ok", validated)
        return validated

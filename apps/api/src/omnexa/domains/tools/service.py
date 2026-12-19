"""Tools domain service."""

from typing import Any
from uuid import UUID

import jsonschema
from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.ai_gateway.service import GatewayService
from omnexa.domains.tools.exceptions import (
    ToolAlreadyExists,
    ToolApprovalRequired,
    ToolError,
    ToolNotEnabled,
    ToolNotFound,
    ToolNotRegistered,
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

    async def create_tool(self, organization_id: UUID, data: Any) -> Tool:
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

        serialized = json_mod.dumps(data)
        if len(serialized.encode()) > TOOL_OUTPUT_MAX:
            truncated = serialized[:TOOL_OUTPUT_MAX]
            return json_mod.loads(truncated), True
        return data, False

    async def _check_permission(self, tool: Tool) -> None:
        pass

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
        if len(expression) > 1000:
            raise ToolValidationFailed(message="expression too long")
        allowed = set("0123456789+-*/.() ")
        if not all(c in allowed for c in expression):
            raise ToolValidationFailed(message="expression contains invalid characters")
        try:
            result = eval(expression, {"__builtins__": {}}, {})
        except Exception as exc:
            raise ToolError(code="tool.eval_error", message=str(exc)) from exc
        return {"result": result}

    async def _execute_db_read(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"data": [], "query": arguments.get("query", "scoped read")}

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
        await self._check_approval(tool, arguments)
        result = await self._execute(tool, arguments)
        validated = self._validate_output(tool, result)
        await self._record_audit(tool, agent_id, arguments, "ok", validated)
        return validated

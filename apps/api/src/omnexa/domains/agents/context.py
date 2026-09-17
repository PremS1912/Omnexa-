"""Agent context assembly."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from omnexa.domains.tools.models import Tool
from omnexa.domains.tools.repository import ToolRepository


async def assemble_context(
    session: AsyncSession,
    organization_id: UUID,
    agent_definition: Any,
    goal: str,
    steps: list[dict[str, Any]],
    tool_repo: ToolRepository,
) -> list[dict[str, Any]]:
    context: list[dict[str, Any]] = []

    if agent_definition.system_instructions:
        context.append(
            {
                'role': 'system',
                'content': agent_definition.system_instructions,
                'source': 'agent_definition',
            }
        )

    context.append(
        {
            'role': 'user',
            'content': f'GOAL: {goal}',
            'source': 'run_goal',
        }
    )

    for step in steps:
        if step.get('tool_result'):
            context.append(
                {
                    'role': 'tool',
                    'content': step['tool_result'],
                    'source': 'tool_result',
                }
            )
        if step.get('output'):
            context.append(
                {
                    'role': 'assistant',
                    'content': step['output'].get('summary', ''),
                    'source': 'agent_step',
                }
            )

    tools = await _get_allowed_tools(tool_repo, organization_id, agent_definition)
    tool_schemas = [{'name': t.name, 'description': t.description or ''} for t in tools]
    if tool_schemas:
        context.append(
            {
                'role': 'system',
                'content': f'Available tools: {tool_schemas}',
                'source': 'tool_registry',
            }
        )

    return context


async def _get_allowed_tools(
    tool_repo: ToolRepository,
    organization_id: UUID,
    agent_definition: Any,
) -> list[Tool]:
    if not agent_definition.allowed_tools:
        return []
    all_tools = await tool_repo.list_tools(organization_id, limit=1000)
    return [t for t in all_tools if t.name in agent_definition.allowed_tools]


def format_memory_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    formatted: list[dict[str, Any]] = []
    for item in items:
        formatted.append(
            {
                'role': 'system',
                'content': f'[Memory] {item.get("content", "")}',
                'source': f'memory:{item.get("scope", "unknown")}',
            }
        )
    return formatted

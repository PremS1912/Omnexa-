"""AI Gateway routes."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from starlette.requests import Request

from omnexa.domains.ai_gateway.exceptions import GatewayNotImplemented
from omnexa.domains.ai_gateway.protocol import ChatCompletionRequest
from omnexa.domains.ai_gateway.service import GatewayService, create_gateway_service_from_config
from omnexa.domains.ai_gateway.schemas import GatewayConfig, GatewayResponse
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User

router = APIRouter(tags=['AI Gateway'])


def get_gateway_service() -> GatewayService:
    """Create gateway service from config."""
    configs: list[GatewayConfig] = []
    return create_gateway_service_from_config(configs)


@router.post('/gateway/chat')
async def gateway_chat(
    request: Request,
    user: User = Depends(get_current_user),
    service: GatewayService = Depends(get_gateway_service),
) -> GatewayResponse:
    """Send a chat completion request through the gateway."""
    body: dict[str, Any] = await request.json()
    chat_req = ChatCompletionRequest(
        model=body.get('model', 'default'),
        messages=body.get('messages', []),
        temperature=body.get('temperature'),
        max_tokens=body.get('max_tokens'),
        timeout=body.get('timeout'),
    )
    provider = body.get('provider', 'test')
    try:
        response = await service.chat(provider, chat_req)
        return GatewayResponse.model_validate(response)
    except GatewayNotImplemented as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=exc.message
        ) from exc


@router.post('/gateway/chat/{provider}/stream')
async def gateway_chat_stream(
    request: Request,
    provider: str,
    user: User = Depends(get_current_user),
    service: GatewayService = Depends(get_gateway_service),
):
    """Stream chat completion from a specific provider."""
    body: dict[str, Any] = await request.json()
    chat_req = ChatCompletionRequest(
        model=body.get('model', 'default'),
        messages=body.get('messages', []),
        stream=True,
        timeout=body.get('timeout'),
    )

    async def event_generator() -> Any:
        try:
            async for chunk in service.stream(provider, chat_req):
                yield f'data: {{"event": "delta", "content": {chr(34)}{chunk.content}{chr(34)}}}\n\n'
            yield f'data: {{"event": "done", "done": true}}\n\n'
        except Exception as exc:
            yield f'data: {{"event": "error", "error": {chr(34)}{str(exc)}{chr(34)}}}\n\n'

    from starlette.responses import StreamingResponse
    return StreamingResponse(
        event_generator(),
        media_type='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
        },
    )
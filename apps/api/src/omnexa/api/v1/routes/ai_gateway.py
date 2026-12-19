"""AI Gateway routes."""

import json
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from starlette.requests import Request
from starlette.responses import StreamingResponse

from omnexa.core.config import settings
from omnexa.domains.ai_gateway.exceptions import (
    GatewayError,
    GatewayNotImplemented,
    ProviderAuthError,
    ProviderBadRequest,
    ProviderContentFiltered,
    ProviderContextOverflow,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUnsupported,
)
from omnexa.domains.ai_gateway.protocol import ChatCompletionRequest
from omnexa.domains.ai_gateway.schemas import GatewayResponse
from omnexa.domains.ai_gateway.service import GatewayService, build_gateway_service
from omnexa.domains.auth.deps import get_current_user
from omnexa.domains.auth.models import User
from omnexa.domains.models.deps import get_model_service
from omnexa.domains.models.service import ModelService

router = APIRouter(tags=["AI Gateway"])


def get_gateway_service() -> GatewayService:
    """Gateway wired from settings; production fails closed (503) when
    no real provider is configured instead of using a fake adapter."""
    return build_gateway_service()


@router.post("/chat")
async def gateway_chat(
    request: Request,
    user: User = Depends(get_current_user),
    service: GatewayService = Depends(get_gateway_service),
    model_service: ModelService = Depends(get_model_service),
) -> GatewayResponse:
    """Send a chat completion request through the gateway."""
    body: dict[str, Any] = await request.json()
    provider = (
        body.get("provider")
        or settings.ai_provider.strip().lower()
        or ("" if settings.is_production else "test")
    )
    model = body.get("model")
    chat_req = ChatCompletionRequest(
        model=model or "default",
        messages=body.get("messages", []),
        temperature=body.get("temperature"),
        max_tokens=body.get("max_tokens"),
        timeout=body.get("timeout"),
    )
    try:
        if model and "/" in model:
            resolved = await model_service.get_by_canonical_id(model)
            if resolved is None or not resolved.is_active:
                raise GatewayNotImplemented(provider=model)
            provider_name = resolved.provider_name or str(resolved.provider_id)
            adapter = service.get_adapter(provider_name)
            try:
                response = await adapter.chat(chat_req)
            except Exception as exc:
                from omnexa.domains.ai_gateway.protocol import (
                    GatewayErrorMapping,
                )

                raise GatewayErrorMapping.from_exception(exc, provider_name) from exc
        else:
            response = await service.chat(provider, chat_req)
        return GatewayResponse.model_validate(response)
    except ProviderNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": exc.code, "message": exc.message, "provider": provider},
        ) from exc
    except GatewayNotImplemented as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message) from exc
    except ProviderUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": exc.code, "message": exc.message, "provider": provider},
        ) from exc
    except ProviderTimeout as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail={"code": exc.code, "message": exc.message, "provider": provider},
        ) from exc
    except ProviderAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": exc.code, "message": exc.message, "provider": provider},
        ) from exc
    except ProviderRateLimited as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": exc.code, "message": exc.message, "provider": provider},
        ) from exc
    except (
        ProviderBadRequest,
        ProviderContextOverflow,
        ProviderUnsupported,
        ProviderContentFiltered,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": exc.code, "message": exc.message, "provider": provider},
        ) from exc
    except GatewayError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": exc.code, "message": exc.message, "provider": provider},
        ) from exc


@router.post("/chat/{provider}/stream")
async def gateway_chat_stream(
    request: Request,
    provider: str,
    user: User = Depends(get_current_user),
    service: GatewayService = Depends(get_gateway_service),
) -> StreamingResponse:
    """Stream chat completion from a specific provider."""
    body: dict[str, Any] = await request.json()
    chat_req = ChatCompletionRequest(
        model=body.get("model", "default"),
        messages=body.get("messages", []),
        stream=True,
        timeout=body.get("timeout"),
    )
    # Fail closed before opening the stream so an unconfigured
    # production deployment gets an honest 503, not a 200 SSE error.
    try:
        service.get_adapter(provider)
    except ProviderNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": exc.code, "message": exc.message, "provider": provider},
        ) from exc
    except GatewayNotImplemented as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message) from exc

    async def event_generator() -> AsyncGenerator[str, None]:
        # Stateless provider passthrough: no conversation rows exist to
        # persist here (chat persistence lives on /conversations/chat/stream).
        # Cancellation/disconnect closes the upstream provider stream.
        import asyncio
        import contextlib

        usage: dict[str, Any] | None = None
        try:
            async with contextlib.aclosing(service.stream(provider, chat_req)) as upstream:
                async for chunk in upstream:
                    if chunk.usage:
                        usage = chunk.usage
                    if chunk.content:
                        yield (
                            "data: "
                            + json.dumps({"event": "delta", "content": chunk.content})
                            + "\n\n"
                        )
                    if await request.is_disconnected():
                        yield (
                            "data: "
                            + json.dumps({"event": "cancelled", "done": True, "partial": True})
                            + "\n\n"
                        )
                        return
            yield ("data: " + json.dumps({"event": "done", "done": True, "usage": usage}) + "\n\n")
        except asyncio.CancelledError:
            raise
        except GatewayError as exc:
            yield (
                "data: "
                + json.dumps(
                    {"event": "error", "done": True, "code": exc.code, "error": exc.message}
                )
                + "\n\n"
            )
        except Exception as exc:
            yield (
                "data: "
                + json.dumps(
                    {
                        "event": "error",
                        "done": True,
                        "code": "gateway.stream_error",
                        "error": str(exc),
                    }
                )
                + "\n\n"
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

"""Chat endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

from app.context import Context

from .models import ChatMessage, ChatReply
from .service import get_history, send_message

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    request_id: UUID
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


@router.get("")
async def history(ctx: Context) -> list[ChatMessage]:
    return get_history(ctx.conn)


@router.post("")
async def chat(request: ChatRequest, ctx: Context) -> ChatReply:
    return await send_message(ctx, str(request.request_id), request.message)

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AssistantResponse(BaseModel):
    answer: str = Field(..., description="Natural language reply for the user.")
    should_update_summary: bool = Field(
        default=False,
        description="Whether the running session summary should be refreshed.",
    )
    session_summary: str | None = Field(
        default=None,
        description="Compact memory summary when summary refresh is needed.",
    )


class MessageRecord(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    timestamp: str = Field(default_factory=utc_now_iso)
    response_json: AssistantResponse | None = None


class ChatSession(BaseModel):
    session_id: str
    title: str
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    summary: str | None = None
    messages: list[MessageRecord] = Field(default_factory=list)


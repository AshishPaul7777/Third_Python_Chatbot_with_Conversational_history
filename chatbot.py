from __future__ import annotations

import json
import os
from typing import Iterable

from dotenv import load_dotenv
from pydantic import ValidationError

from models import AssistantResponse, ChatSession, MessageRecord

try:
    from google import genai
except ImportError:  # pragma: no cover
    genai = None

load_dotenv()


SUMMARY_TRIGGER_TURNS = 10
RECENT_CONTEXT_MESSAGES = 8


def build_session_title(first_user_message: str) -> str:
    cleaned = " ".join(first_user_message.strip().split())
    if not cleaned:
        return "New Session"
    return cleaned[:40] + ("..." if len(cleaned) > 40 else "")


def _format_messages(messages: Iterable[MessageRecord]) -> str:
    return "\n".join(f"{message.role}: {message.content}" for message in messages)


def _build_prompt(session: ChatSession, user_message: str) -> str:
    recent_messages = session.messages[-RECENT_CONTEXT_MESSAGES:]
    return f"""
You are a helpful assistant inside a Streamlit chatbot app.

Return only valid JSON with this exact shape:
{{
  "answer": "string",
  "should_update_summary": true or false,
  "session_summary": "string or null"
}}

Rules:
- Do not return markdown fences.
- The "answer" field must contain the full user-facing reply.
- Set "should_update_summary" to true only when the conversation has reached at least {SUMMARY_TRIGGER_TURNS} turns and the running summary should be refreshed.
- When "should_update_summary" is true, provide a compact "session_summary" that preserves durable context, preferences, open tasks, and decisions.
- When "should_update_summary" is false, set "session_summary" to null.

Existing session summary:
{session.summary or "None"}

Recent conversation:
{_format_messages(recent_messages) or "No prior messages."}

Latest user message:
user: {user_message}
""".strip()


def _offline_response(session: ChatSession, user_message: str) -> AssistantResponse:
    non_system_turns = len(session.messages) + 1
    should_update_summary = non_system_turns >= SUMMARY_TRIGGER_TURNS
    summary = None
    if should_update_summary:
        recent_context = " | ".join(msg.content for msg in session.messages[-4:])
        summary = f"Conversation summary: {recent_context} | Latest user request: {user_message}"[:400]

    return AssistantResponse(
        answer=(
            "GEMINI_API_KEY is not set, so this is a local fallback reply. "
            f"You said: {user_message}"
        ),
        should_update_summary=should_update_summary,
        session_summary=summary,
    )


def generate_response(session: ChatSession, user_message: str) -> AssistantResponse:
    if genai is None or not os.getenv("GEMINI_API_KEY"):
        return _offline_response(session, user_message)

    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = _build_prompt(session, user_message)

    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config={
            "response_mime_type": "application/json",
            "response_schema": AssistantResponse,
        },
    )
    raw_text = getattr(response, "text", "") or ""

    try:
        payload = json.loads(raw_text)
        return AssistantResponse.model_validate(payload)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ValueError(f"Model did not return valid AssistantResponse JSON: {raw_text}") from exc


def append_user_message(session: ChatSession, user_message: str) -> None:
    if not session.messages:
        session.title = build_session_title(user_message)
    session.messages.append(MessageRecord(role="user", content=user_message))


def append_assistant_message(session: ChatSession, assistant_response: AssistantResponse) -> None:
    session.messages.append(
        MessageRecord(
            role="assistant",
            content=assistant_response.answer,
            response_json=assistant_response,
        )
    )
    if assistant_response.should_update_summary and assistant_response.session_summary:
        session.summary = assistant_response.session_summary

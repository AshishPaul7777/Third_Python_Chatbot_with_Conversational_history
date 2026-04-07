from __future__ import annotations

import uuid
from datetime import datetime, timezone

import streamlit as st

from chatbot import append_assistant_message, append_user_message, generate_response
from models import ChatSession
from storage import delete_session, load_all_sessions, rename_session, save_session


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_session() -> ChatSession:
    session_id = str(uuid.uuid4())
    return ChatSession(session_id=session_id, title="New Session")


def initialize_state() -> None:
    if "sessions" not in st.session_state:
        stored_sessions = load_all_sessions()
        st.session_state.sessions = {session.session_id: session for session in stored_sessions}

    if "active_session_id" not in st.session_state:
        existing_ids = list(st.session_state.sessions.keys())
        if existing_ids:
            st.session_state.active_session_id = existing_ids[0]
        else:
            session = new_session()
            st.session_state.sessions[session.session_id] = session
            save_session(session)
            st.session_state.active_session_id = session.session_id


def get_active_session() -> ChatSession:
    return st.session_state.sessions[st.session_state.active_session_id]


def persist_session(session: ChatSession) -> None:
    session.updated_at = utc_now_iso()
    st.session_state.sessions[session.session_id] = session
    save_session(session)


def render_sidebar() -> None:
    st.sidebar.title("Sessions")

    if st.sidebar.button("New chat", use_container_width=True):
        session = new_session()
        persist_session(session)
        st.session_state.active_session_id = session.session_id
        st.rerun()

    for session in load_all_sessions():
        label = session.title or "Untitled Session"
        with st.sidebar.expander(
            label,
            expanded=session.session_id == st.session_state.active_session_id,
        ):
            if st.button("Open", key=f"open-{session.session_id}", use_container_width=True):
                st.session_state.sessions[session.session_id] = session
                st.session_state.active_session_id = session.session_id
                st.rerun()

            new_title = st.text_input(
                "Rename session",
                value=label,
                key=f"title-{session.session_id}",
            ).strip()
            if st.button("Save title", key=f"rename-{session.session_id}", use_container_width=True):
                if new_title:
                    rename_session(session.session_id, new_title)
                    session.title = new_title
                    st.session_state.sessions[session.session_id] = session
                    st.rerun()

            if st.button("Delete", key=f"delete-{session.session_id}", use_container_width=True):
                delete_session(session.session_id)
                st.session_state.sessions.pop(session.session_id, None)
                remaining_sessions = load_all_sessions()
                if not remaining_sessions:
                    replacement = new_session()
                    persist_session(replacement)
                    st.session_state.active_session_id = replacement.session_id
                elif st.session_state.active_session_id == session.session_id:
                    st.session_state.active_session_id = remaining_sessions[0].session_id
                st.rerun()


def render_chat(session: ChatSession) -> None:
    st.title("Persistent SQLite Chatbot")
    st.caption("Conversation history is stored in SQLite and restored after reloads.")

    if session.summary:
        st.info(f"Summary memory: {session.summary}")

    for message in session.messages:
        with st.chat_message(message.role):
            st.write(message.content)
            if message.role == "assistant" and message.response_json:
                with st.expander("Validated JSON response", expanded=False):
                    st.json(message.response_json.model_dump(mode="json"))


def handle_user_input(session: ChatSession) -> None:
    prompt = st.chat_input("Ask something...")
    if not prompt:
        return

    append_user_message(session, prompt)
    persist_session(session)

    with st.chat_message("user"):
        st.write(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                assistant_response = generate_response(session, prompt)
            except Exception as exc:
                st.error(f"Response validation failed: {exc}")
                return
            append_assistant_message(session, assistant_response)
            persist_session(session)
            st.write(assistant_response.answer)
            with st.expander("Validated JSON response", expanded=False):
                st.json(assistant_response.model_dump(mode="json"))

    st.rerun()


def main() -> None:
    st.set_page_config(page_title="Persistent Chatbot", layout="wide")
    initialize_state()
    render_sidebar()
    session = get_active_session()
    render_chat(session)
    handle_user_input(session)


if __name__ == "__main__":
    main()

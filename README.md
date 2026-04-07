# Persistent Streamlit Chatbot

This app provides:

- Conversation history in the main chat area
- Sidebar session list
- Sidebar rename and delete actions
- SQLite-backed session persistence across reloads
- Separate SQLite tables for sessions and messages
- Summary memory after 10 turns
- JSON-only assistant responses validated with Pydantic

## Run

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Environment

Set a Gemini API key to use a real model response:

```bash
set GEMINI_API_KEY=your_key_here
```

Or use a local `.env` file:

```env
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-2.5-flash
```

Optional model override:

```bash
set GEMINI_MODEL=gemini-2.5-flash
```

Without an API key, the app still works with a local fallback response so the UI and persistence can be tested.

## Storage

The app creates `data/chatbot.sqlite3`.
Session metadata is stored in `sessions`.
Individual messages are stored in `messages` and linked by `session_id`.

"""Long-term memory: a LangGraph Store that keeps user preferences across runs.

The checkpointer remembers ONE run (thread) so a paused run can resume. The Store is
keyed by user, not by thread, so it outlives runs: e.g. a user who asked for briefs in
USD once gets USD next time without saying so.
"""

from __future__ import annotations

import sqlite3

from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

PREFS_KEY = "preferences"


def namespace(user_id: str) -> tuple[str, str]:
    return ("users", user_id or "default")


def open_store(path: str | None) -> BaseStore:
    """SQLite-backed store (survives restarts); in-memory when path is None or ':memory:'."""
    if not path or path == ":memory:":
        return InMemoryStore()
    from langgraph.store.sqlite import SqliteStore

    store = SqliteStore(sqlite3.connect(path, check_same_thread=False, isolation_level=None))
    store.setup()
    return store


def load_preferences(store: BaseStore | None, user_id: str) -> dict:
    if store is None:
        return {}
    item = store.get(namespace(user_id), PREFS_KEY)
    return dict(item.value) if item else {}


def save_preferences(store: BaseStore | None, user_id: str, updates: dict) -> None:
    if store is None or not updates:
        return
    prefs = load_preferences(store, user_id)
    prefs.update({k: v for k, v in updates.items() if v})
    store.put(namespace(user_id), PREFS_KEY, prefs)

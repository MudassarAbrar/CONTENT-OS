"""A SQLite-backed response cache for development runs.

LangChain ships an in-memory cache in ``langchain_core``.  It disappears when the
process exits, which is not enough for a project where one agent run costs
several API calls.  This cache keeps the same ``BaseCache`` interface but writes
to a local SQLite file, so repeated dev runs and tests reuse earlier replies.

Security note: values are stored as JSON and rebuilt with LangChain's
``messages_from_dict`` helper.  Nothing is unpickled, so opening the cache file
cannot execute code.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from langchain_core.caches import BaseCache, RETURN_VAL_TYPE
from langchain_core.messages import messages_from_dict, message_to_dict
from langchain_core.outputs import ChatGeneration, Generation


def _encode_generation(generation: Generation) -> dict[str, Any]:
    """Turn one generation into plain JSON data."""
    data: dict[str, Any] = {
        "text": generation.text,
        "generation_info": generation.generation_info,
    }
    if isinstance(generation, ChatGeneration):
        data["message"] = message_to_dict(generation.message)
    return data


def _decode_generation(data: dict[str, Any]) -> Generation:
    """Rebuild a generation from the JSON data written by ``_encode_generation``."""
    if "message" in data:
        message = messages_from_dict([data["message"]])[0]
        return ChatGeneration(
            message=message,  # type: ignore[arg-type]
            generation_info=data.get("generation_info"),
        )
    return Generation(
        text=data.get("text", ""),
        generation_info=data.get("generation_info"),
    )


class SQLiteCache(BaseCache):
    """Persist LangChain LLM responses in a local SQLite database.

    The cache key is a SHA-256 of the serialized prompt plus the model
    configuration string, so changing the model, temperature, or message list
    produces a different key.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        table: str = "llm_cache",
        timeout_seconds: float = 5.0,
    ) -> None:
        if not table.replace("_", "").isalnum():
            msg = f"Unsafe SQLite table name: {table!r}"
            raise ValueError(msg)
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.table = table
        self.timeout_seconds = timeout_seconds
        self._lock = threading.Lock()
        self._init_db()

    # -- connection helpers -------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            str(self.path), timeout=self.timeout_seconds, check_same_thread=False
        )
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _init_db(self) -> None:
        with self._lock, self._connect() as connection:
            connection.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self.table} (
                    cache_key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )

    @staticmethod
    def _key(prompt: str, llm_string: str) -> str:
        digest = hashlib.sha256()
        digest.update(prompt.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(llm_string.encode("utf-8"))
        return digest.hexdigest()

    # -- BaseCache interface ------------------------------------------------
    def lookup(self, prompt: str, llm_string: str) -> RETURN_VAL_TYPE | None:
        key = self._key(prompt, llm_string)
        with self._lock, self._connect() as connection:
            row = connection.execute(
                f"SELECT value_json FROM {self.table} WHERE cache_key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        try:
            payload = json.loads(row[0])
            return [_decode_generation(item) for item in payload]
        except (KeyError, TypeError, ValueError):
            # A corrupt line is a cache miss, never a crash in the agent.
            return None

    def update(
        self, prompt: str, llm_string: str, return_val: RETURN_VAL_TYPE
    ) -> None:
        key = self._key(prompt, llm_string)
        payload = json.dumps(
            [_encode_generation(item) for item in return_val],
            ensure_ascii=False,
        )
        with self._lock, self._connect() as connection:
            connection.execute(
                f"""
                INSERT INTO {self.table} (cache_key, value_json, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    value_json = excluded.value_json,
                    created_at = excluded.created_at
                """,
                (key, payload, time.time()),
            )

    def clear(self, **kwargs: Any) -> None:
        """Delete every cached response, or only entries older than N seconds."""
        older_than = kwargs.get("older_than_seconds")
        with self._lock, self._connect() as connection:
            if older_than is None:
                connection.execute(f"DELETE FROM {self.table}")
            else:
                cutoff = time.time() - float(older_than)
                connection.execute(
                    f"DELETE FROM {self.table} WHERE created_at < ?", (cutoff,)
                )

    # -- convenience ---------------------------------------------------------
    def __len__(self) -> int:
        with self._lock, self._connect() as connection:
            row = connection.execute(f"SELECT COUNT(*) FROM {self.table}").fetchone()
        return int(row[0]) if row else 0

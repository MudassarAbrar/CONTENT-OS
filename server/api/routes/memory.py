"""Memory store endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/memory", tags=["memory"])


class MemoryItem(BaseModel):
    text: str
    kind: str = "semantic"
    user_id: str = "creator"


@router.get("")
async def list_memory(user_id: str = "creator"):
    try:
        from contentos.memory.store import MemoryStore, sqlite_store
        from contentos.settings import PROJECT_ROOT

        path = PROJECT_ROOT / "data" / "memory" / "store.sqlite3"
        if not path.exists():
            return {"items": []}
        with sqlite_store(path) as store:
            mem = MemoryStore(store, user_id)
            records = mem.list()
        return {"items": [r.as_dict() for r in records]}
    except Exception:
        return {"items": []}


@router.delete("/{key}")
async def delete_memory(key: str, kind: str = "semantic", user_id: str = "creator"):
    try:
        from contentos.memory.store import MemoryStore, sqlite_store
        from contentos.settings import PROJECT_ROOT

        path = PROJECT_ROOT / "data" / "memory" / "store.sqlite3"
        with sqlite_store(path) as store:
            mem = MemoryStore(store, user_id)
            mem.delete(kind, key)
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(400, str(exc))

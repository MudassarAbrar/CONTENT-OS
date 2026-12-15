"""On-demand social image and video generation."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from contentos.media.generation import (
    MediaGenerationError,
    MediaRequestRejected,
    generate_media_bundle,
    media_file_path,
)

router = APIRouter(prefix="/api/media", tags=["media"])


class GenerateMediaInput(BaseModel):
    prompt: str = Field(min_length=1, max_length=2_000)
    platform: Literal["linkedin", "instagram"]
    duration_seconds: int = Field(default=4, ge=3, le=10)


@router.post("/generate")
async def generate_media(request: GenerateMediaInput):
    """Generate a thumbnail and short video only after an explicit user action."""
    try:
        result = await run_in_threadpool(
            generate_media_bundle,
            request.prompt,
            platform=request.platform,
            duration_seconds=request.duration_seconds,
        )
    except MediaRequestRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except MediaGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    media_id = result["id"]
    for kind in ("thumbnail", "video"):
        asset = result[kind]
        if isinstance(asset, dict):
            asset["url"] = f"/api/media/{media_id}/{kind}"
    return result


@router.get("/{media_id}/{kind}")
async def get_generated_media(media_id: str, kind: str):
    """Serve only files addressed by an opaque generation ID and known media kind."""
    path = media_file_path(media_id, kind)
    if path is None:
        raise HTTPException(status_code=404, detail="Generated media not found")
    media_type = "image/jpeg" if kind == "thumbnail" else "video/mp4"
    return FileResponse(path, media_type=media_type)


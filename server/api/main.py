"""FastAPI bridge over the CONTENT OS LangGraph campaign pipeline."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from server.api.routes.campaigns import router as campaigns_router
from server.api.routes.approvals import router as approvals_router
from server.api.routes.memory import router as memory_router
from server.api.health import router as health_router

app = FastAPI(title="CONTENT OS API", version="0.1.0", docs_url="/api/docs")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:4173",
        "http://localhost:3000",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(campaigns_router)
app.include_router(approvals_router)
app.include_router(memory_router)


@app.exception_handler(Exception)
async def global_error(request, exc):
    return JSONResponse(
        {"error": "An internal error occurred.", "type": type(exc).__name__},
        status_code=500,
    )

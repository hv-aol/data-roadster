from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .auth import init_users_db
from .db import get_backend_mode, init_dev_db_if_needed
from .logging_config import setup_logging
from .routers.analytics import router as analytics_router
from .routers.analytics import warm_caches_for_desks
from .routers.auth_router import router as auth_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    setup_logging()
    init_users_db()
    init_dev_db_if_needed()
    if get_backend_mode() == "postgres" and os.environ.get("ROADSTER_DISABLE_WARMUP") != "1":
        threading.Thread(target=warm_caches_for_desks, kwargs={"loop": True}, daemon=True).start()
    yield


app = FastAPI(
    title="Data Pulse Analytics API",
    version="0.3.0",
    description="Read-only analytics dashboard backend with SQLite/bcrypt login, desk_id RBAC, 1M-row CSV streaming, and LangChain4j SQL gateway.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(analytics_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "mode": get_backend_mode()}

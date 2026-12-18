import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.database import AsyncSessionLocal, init_db
from app.routes.auth import router as auth_router
from app.routes.purchases import router as purchases_router
from app.routes.rules import router as rules_router
from app.seed import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    if os.getenv("AUTO_SEED_DEMO", "false").strip().lower() in ("1", "true", "yes"):
        async with AsyncSessionLocal() as db:
            await seed_database(db)
    yield


app = FastAPI(
    title="Receipt Spending Tracker API",
    version="0.3.0",
    description=(
        "Async REST API for reading NFC-e receipts, classifying household spending, "
        "and comparing product prices across stores."
    ),
    lifespan=lifespan,
)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:8501,http://127.0.0.1:8501"
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    """Measure request latency and expose it via X-Process-Time header."""
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - start
    response.headers["X-Process-Time"] = f"{elapsed:.4f}"
    return response


app.include_router(auth_router)
app.include_router(purchases_router)
app.include_router(rules_router)


@app.get("/health", tags=["System"])
async def health_check():
    """Return API health status."""
    return {"status": "ok"}

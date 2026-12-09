from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import init_db
from app.routes.auth import router as auth_router
from app.routes.purchases import router as purchases_router
from app.routes.rules import router as rules_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Receipt Spending Tracker API",
    version="0.2.0",
    description=(
        "REST API for reading NFC-e receipts, classifying household spending, "
        "and comparing product prices across stores."
    ),
    lifespan=lifespan,
)

app.include_router(auth_router)
app.include_router(purchases_router)
app.include_router(rules_router)


@app.get("/health", tags=["System"])
def health_check():
    """Return API health status."""
    return {"status": "ok"}

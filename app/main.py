from fastapi import FastAPI
from sqlalchemy import text

import os

os.environ["CREDENCE_RUNTIME"] = "1"
from .database import engine
from .routers import (
    account,
    products,
    blockchain,
    trust,
    applications,
    auth,
    ledger,
    loans,
    profile,
    wallet,
)

from contextlib import asynccontextmanager
import asyncio
import logging
from .database import SessionLocal


def anchors():
    with blockchain.sync_lock, SessionLocal() as db:
        result = blockchain.checkpoint(db, "sync")
        if not result.get("valid"):
            raise RuntimeError("Chain prefix mismatch")


@asynccontextmanager
async def lifespan(app):
    async def worker():
        head = None
        while True:
            try:
                with SessionLocal() as session:
                    current = session.scalar(
                        text("SELECT digest FROM ledger_head WHERE id=1")
                    )
                if head != current:
                    await asyncio.to_thread(anchors)
                    head = current
            except Exception:
                logging.exception(
                    "Checkpoint pending. Retrying after the next interval"
                )
                await asyncio.sleep(25)
            await asyncio.sleep(5)

    enabled = os.environ.get("AUTO_ANCHOR", "true").lower() == "true"
    task = asyncio.create_task(worker()) if enabled else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


app = FastAPI(
    lifespan=lifespan,
    title="Smart Lending Platform",
    version="2.0.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    description="AI-assisted, blockchain-style verifiable lending (simulated funds, synthetic data).",
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.update(
        {
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'",
        }
    )
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


for r in (
    account.router,
    products.router,
    blockchain.router,
    trust.router,
    auth.router,
    profile.router,
    wallet.router,
    applications.router,
    loans.router,
    ledger.router,
):
    app.include_router(r)


@app.get("/health", tags=["System"])
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


# Mount the compiled UI last so the existing API routes retain priority.
from pathlib import Path
from fastapi.staticfiles import StaticFiles

app.mount(
    "/",
    StaticFiles(
        directory=Path(__file__).resolve().parents[1] / "public",
        html=True,
        check_dir=False,
    ),
    name="dashboard",
)

"""FastAPI app: CORS, routers, startup."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import documents, eval, health, query
from app.config import get_settings
from app.db import get_engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings().ensure_dirs()
    get_engine()  # creates tables
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="DocLens", version=__version__, lifespan=lifespan)

    if settings.public_mode and not settings.public_uploads:

        @app.middleware("http")
        async def refuse_uploads(request: Request, call_next):
            """Answer before the body is read, so nobody can fill the server's disk."""
            if request.method == "POST" and request.url.path.startswith("/api/documents"):
                return JSONResponse({"detail": "Uploads are disabled on the public demo."}, 403)
            return await call_next(request)

    app.add_middleware(  # added last, so it also puts CORS headers on refused requests
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(health.router)
    app.include_router(documents.router)
    app.include_router(query.router)
    app.include_router(eval.router)
    return app


app = create_app()

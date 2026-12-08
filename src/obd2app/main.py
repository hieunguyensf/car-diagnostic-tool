"""FastAPI application. The browser is a client; this process owns the adapter."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from obd2app import __version__
from obd2app.api.errors import AppError
from obd2app.api.routes import router
from obd2app.api.ws import router as ws_router
from obd2app.core.db import Database
from obd2app.core.session import Session
from obd2app.settings import ROOT, AppConfig, VehicleProfile, data_dir, load_config, load_vehicle

_WEB_CANDIDATES = (
    ROOT / "src" / "obd2app" / "web",
    ROOT / "web" / "dist",
)


def create_app(
    cfg: AppConfig | None = None,
    vehicle: VehicleProfile | None = None,
    db: Database | None = None,
) -> FastAPI:
    config = cfg or load_config()
    profile = vehicle or load_vehicle()
    database = db or Database(data_dir(config) / "obd2.sqlite")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        session = Session(config, profile, database)
        app.state.session = session
        app.state.config = config
        session.start(asyncio.get_running_loop())
        yield
        session.stop()

    app = FastAPI(title="obd2-garage", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.server.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def _app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status,
            content={"error": {"code": exc.code, "message": exc.message, "detail": exc.detail}},
        )

    @app.middleware("http")
    async def _auth(request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.url.path in {"/api/health", "/api/openapi.json", "/openapi.json"}:
            return await call_next(request)
        host = config.server.host
        if host not in {"127.0.0.1", "localhost", "::1"}:
            token = __import__("os").environ.get(config.server.auth_token_env, "")
            header = request.headers.get("authorization", "")
            supplied = header.removeprefix("Bearer ").strip()
            if request.url.path.startswith("/ws"):
                supplied = request.query_params.get("token", supplied)
            if not token or supplied != token:
                return JSONResponse(
                    status_code=401,
                    content={
                        "error": {
                            "code": "unauthorized",
                            "message": "bearer token required",
                            "detail": {},
                        }
                    },
                )
        return await call_next(request)

    app.include_router(router)
    app.include_router(ws_router)

    web = next((path for path in _WEB_CANDIDATES if (path / "index.html").is_file()), None)
    if web is not None:
        assets = web / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str) -> FileResponse:
            target = web / path
            if path and target.is_file():
                return FileResponse(target)
            return FileResponse(web / "index.html")

    return app


app = create_app()

# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""The web application: the screen, the API and the health checks."""

from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily
from starlette.responses import HTMLResponse

from zqautonxg.api.v1 import data, workflows
from zqautonxg.config import (
    APP_BRAND,
    APP_DESCRIPTION,
    APP_NAME,
    APP_VERSION,
    GIT_COMMIT,
    Settings,
)
from zqautonxg.models.workflow import SignIn
from zqautonxg.security import COOKIE, SESSION_SECONDS, Guard, GuardMiddleware
from zqautonxg.service import Service

logger = logging.getLogger("zqautonxg")
WEB = Path(__file__).parent / "web"
VERCEL_SCRIPTS = (
    '<script defer src="/_vercel/insights/script.js"></script>\n'
    '  <script defer src="/_vercel/speed-insights/script.js"></script>'
)


class RunMetrics:
    """Numbers for Prometheus, read from the running engine."""

    def __init__(self, app: FastAPI) -> None:
        self.app = app

    def collect(self):
        service = getattr(self.app.state, "service", None)
        if service is None:
            return
        runs = CounterMetricFamily(
            "zqautonxg_runs", "Runs finished since the app started", labels=["result"]
        )
        for result, count in service.engine.finished.items():
            runs.add_metric([result], count)
        yield runs
        yield GaugeMetricFamily(
            "zqautonxg_automations_on",
            "Automations that are turned on",
            value=len(service.storage.list_workflows("on")),
        )
        yield GaugeMetricFamily(
            "zqautonxg_clock_running",
            "1 while the clock that starts automations is running",
            value=int(service.clock_running),
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    guard = Guard(settings)
    started = time.time()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.hosted_preview:
            yield
            return
        app.state.service = Service(settings)
        app.state.service.open()
        logger.info("%s %s is ready", APP_NAME, APP_VERSION)
        try:
            yield
        finally:
            app.state.service.close()
            app.state.service = None

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description=f"{APP_DESCRIPTION}. {APP_BRAND}",
        license_info={
            "name": "Apache License 2.0",
            "url": "https://www.apache.org/licenses/LICENSE-2.0",
        },
        lifespan=lifespan,
    )
    app.state.service = None
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(GuardMiddleware, guard=guard)
    app.include_router(workflows.router, prefix="/api/v1")
    app.include_router(data.router, prefix="/api/v1")

    registry = CollectorRegistry(auto_describe=False)
    registry.register(RunMetrics(app))

    page = (WEB / "index.html").read_text(encoding="utf-8")
    page = page.replace("{{version}}", APP_VERSION).replace(
        "<!--hosting-->", VERCEL_SCRIPTS if settings.hosted_preview else ""
    )

    @app.get("/", include_in_schema=False)
    @app.get("/ui", include_in_schema=False)
    def screen() -> HTMLResponse:
        return HTMLResponse(page, headers={"Cache-Control": "no-cache"})

    app.mount("/ui", StaticFiles(directory=WEB), name="web")

    @app.get("/api/v1/info", tags=["app"])
    def info() -> dict[str, Any]:
        return {
            "platform": APP_NAME,
            "version": APP_VERSION,
            "brand": APP_BRAND,
            "description": APP_DESCRIPTION,
            "license": "Apache License 2.0",
        }

    @app.get("/api/v1/session", tags=["app"])
    def session(request: Request) -> dict[str, str]:
        """Whether this visitor may use the app, and if not, why."""
        return {"state": guard.state(request)}

    @app.post("/api/v1/session", tags=["app"])
    def sign_in(body: SignIn, request: Request, response: Response) -> dict[str, str]:
        if not settings.access_code or settings.hosted_preview:
            raise HTTPException(404, "This copy has no access code.")
        try:
            cookie = guard.sign_in(body.code)
        except PermissionError as exc:
            raise HTTPException(429, str(exc)) from exc
        if cookie is None:
            raise HTTPException(401, "That code is not right.")
        response.set_cookie(
            COOKIE,
            cookie,
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
        )
        return {"state": "open"}

    @app.get("/health", tags=["app"])
    def health() -> dict[str, Any]:
        """Says that the program is running."""
        return {
            "status": "healthy",
            "platform": APP_NAME,
            "version": APP_VERSION,
            "uptime_seconds": round(time.time() - started, 3),
            "timestamp": time.time(),
        }

    @app.get("/readyz", tags=["app"])
    def ready(response: Response) -> dict[str, Any]:
        """Says that the program can do its work."""
        service: Service | None = app.state.service
        good = settings.hosted_preview or service is not None
        response.status_code = 200 if good else 503
        return {
            "status": "ready" if good else "starting",
            "platform": APP_NAME,
            "version": APP_VERSION,
            "git_commit": GIT_COMMIT,
        }

    @app.get("/version", tags=["app"])
    def version() -> dict[str, str]:
        return {
            "platform": APP_NAME,
            "version": APP_VERSION,
            "brand": APP_BRAND,
            "build_date": os.getenv("BUILD_DATE", "unknown"),
            "git_commit": GIT_COMMIT,
        }

    @app.get("/status", tags=["app"])
    def status() -> dict[str, Any]:
        """Real checks, made at this moment. Nothing here is assumed."""
        service: Service | None = app.state.service
        parts: dict[str, dict[str, str]] = {}

        def check(name: str, test, good: str, bad: str) -> None:
            try:
                fine = bool(test())
            except Exception:
                logger.exception("The %s check failed", name)
                fine = False
            parts[name] = {
                "status": "ready" if fine else "unavailable",
                "message": good if fine else bad,
            }

        if service is None:
            parts["app"] = {"status": "unavailable", "message": "The app is starting."}
        else:
            check(
                "saved_data",
                service.storage.check,
                "Your data can be saved.",
                "Your data cannot be saved. Check that the disk is not full.",
            )
            check(
                "clock",
                lambda: service.clock_running,
                "Automations start on time.",
                "Automations are not starting by themselves. Restart the app.",
            )
            check(
                "files",
                lambda: os.access(settings.files_dir, os.R_OK | os.W_OK),
                "The files folder can be used.",
                "The files folder cannot be used.",
            )
        healthy = all(part["status"] == "ready" for part in parts.values())
        return {
            "status": "healthy" if healthy else "unhealthy",
            "platform": APP_NAME,
            "version": APP_VERSION,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "uptime_seconds": round(time.time() - started, 3),
            "components": parts,
        }

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()

"""Shared pieces for the tests: a real small website and a real app instance."""

from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from zqautonxg.app import create_app
from zqautonxg.config import Settings
from zqautonxg.service import Service


class Website:
    """A web server on this computer whose pages the tests can change."""

    def __init__(self) -> None:
        self.pages: dict[str, tuple[int, str, bytes, dict[str, str]]] = {}
        self.received: list[dict] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                size = int(self.headers.get("content-length") or 0)
                site.received.append(
                    {
                        "method": self.command,
                        "path": self.path,
                        "body": self.rfile.read(size),
                        "headers": dict(self.headers),
                    }
                )
                status, kind, body, extra = site.pages.get(
                    self.path, (404, "text/html", b"missing", {})
                )
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                for key, value in extra.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _answer

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def page(self, path, body, status=200, kind="text/html; charset=utf-8", **extra):
        body = body.encode() if isinstance(body, str) else body
        self.pages[path] = (status, kind, body, extra)
        return self.address + path


@pytest.fixture
def website():
    site = Website()
    yield site
    site.server.shutdown()
    site.server.server_close()


@pytest.fixture
def settings(tmp_path):
    return Settings(
        data_dir=tmp_path / "data", access_code="", hosted_preview=False, background=False
    )


@pytest.fixture
def service(settings):
    running = Service(settings)
    running.open()
    # The test website is on this computer, which automations may not open by default.
    running.storage.set_setting("allow_private_network", True)
    yield running
    running.close()


HEADERS = {"X-ZQ-Request": "1"}


def local_client(app, **options):
    return TestClient(
        app,
        base_url="http://localhost:8000",
        client=("127.0.0.1", 50000),
        headers=HEADERS,
        **options,
    )


@pytest.fixture
def client(settings):
    with local_client(create_app(settings)) as value:
        value.app.state.service.storage.set_setting("allow_private_network", True)
        yield value


def make(service, steps, trigger=None, name="Test"):
    """Save an automation made of (id, kind, settings) and return it."""
    return service.storage.create_workflow(
        {
            "name": name,
            "trigger": trigger or {"type": "manual", "config": {}},
            "steps": [
                {"id": step[0], "type": step[1], "config": step[2], **(step[3] if len(step) > 3 else {})}
                for step in steps
            ],
        }
    )


def finish(service, run_id, seconds=10):
    """Wait for a run to end and return what was recorded."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        run = service.storage.get_run(run_id)
        if run["status"] != "running" and not service.engine.is_active(run["workflow_id"]):
            return run
        time.sleep(0.01)
    raise AssertionError(f"The run did not finish: {service.storage.get_run(run_id)}")


def run(service, workflow, **options):
    return finish(service, service.run_now(workflow["id"], **options)["id"])

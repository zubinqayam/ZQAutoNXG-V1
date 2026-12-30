# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Start the app on this computer and open it in the browser."""

from __future__ import annotations

import argparse
import logging
import os
import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from zqautonxg.config import APP_NAME, APP_VERSION


def _free_port(host: str, wanted: int) -> int:
    for port in range(wanted, wanted + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as test:
            if os.name == "posix":
                # Lets the app open again straight after it was closed.
                test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                test.bind((host, port))
                return port
            except OSError:
                continue
    raise SystemExit(f"No free port was found near {wanted}.")


def _already_open(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as answer:
            return APP_NAME.encode() in answer.read()
    except OSError:
        return False


def _open_when_ready(address: str) -> None:
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"{address}/readyz", timeout=1):
                webbrowser.open(address)
                return
        except OSError:
            time.sleep(0.5)


def main() -> None:
    parser = argparse.ArgumentParser(prog="zqautonxg", description=APP_NAME)
    parser.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "WARNING").upper())

    local = options.host in {"127.0.0.1", "localhost", "::1"}
    if not local and not os.getenv("ZQ_ACCESS_CODE"):
        raise SystemExit(
            "To let other devices in, first set an access code in ZQ_ACCESS_CODE."
        )
    show = not (options.no_browser or os.getenv("ZQ_NO_BROWSER"))
    if local and _already_open(options.port):
        print(f"{APP_NAME} is already open at http://localhost:{options.port}")
        if show:
            webbrowser.open(f"http://localhost:{options.port}")
        return
    port = _free_port(options.host, options.port) if local else options.port
    address = f"http://localhost:{port}"
    print(f"\n  {APP_NAME} {APP_VERSION}\n")
    print(f"  Open {address} in your browser.")
    print("  Keep this window open. Your automations stop when you close it.\n")
    if show:
        threading.Thread(target=_open_when_ready, args=(address,), daemon=True).start()
    uvicorn.run(
        "zqautonxg.app:app", host=options.host, port=port, log_level="warning"
    )


if __name__ == "__main__":
    main()

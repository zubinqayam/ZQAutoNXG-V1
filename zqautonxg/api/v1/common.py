# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Shared access to the running service, and plain answers for problems."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from zqautonxg.engine import BusyError, NotReadyError
from zqautonxg.service import Service
from zqautonxg.storage import NotFoundError


def _service(request: Request) -> Service:
    service = getattr(request.app.state, "service", None)
    if service is None:
        raise HTTPException(503, "The app is still starting.")
    return service


ServiceDep = Annotated[Service, Depends(_service)]


def problem(exc: Exception) -> HTTPException:
    """Turn a known problem into an answer that the screen can show."""
    if isinstance(exc, NotFoundError):
        return HTTPException(404, str(exc))
    if isinstance(exc, BusyError):
        return HTTPException(409, str(exc))
    if isinstance(exc, NotReadyError):
        return HTTPException(422, {"message": str(exc), "problems": exc.problems})
    raise exc


KNOWN = (NotFoundError, BusyError, NotReadyError)

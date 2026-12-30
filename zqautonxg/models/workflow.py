# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""What the app accepts from the screen."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Trigger(Strict):
    type: str = Field(default="manual", max_length=40)
    config: dict[str, Any] = Field(default_factory=dict)


class Step(Strict):
    id: str = Field(min_length=1, max_length=31)
    type: str = Field(max_length=40)
    name: str = Field(default="", max_length=120)
    config: dict[str, Any] = Field(default_factory=dict)
    retries: int = Field(default=0, ge=0, le=5)
    on_error: Literal["stop", "continue"] = "stop"


class WorkflowCreate(Strict):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    trigger: Trigger = Field(default_factory=Trigger)
    steps: list[Step] = Field(default_factory=list, max_length=30)


class WorkflowUpdate(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    trigger: Trigger | None = None
    steps: list[Step] | None = Field(default=None, max_length=30)


class RunRequest(Strict):
    practice: bool = False


class Words(Strict):
    text: str = Field(min_length=1, max_length=500)


class SignIn(Strict):
    code: str = Field(max_length=200)


class EmailAccount(Strict):
    host: str = Field(default="", max_length=200)
    port: int = Field(default=587, ge=1, le=65535)
    security: Literal["starttls", "tls", "none"] = "starttls"
    user: str = Field(default="", max_length=200)
    # None keeps the password that is already saved.
    password: str | None = Field(default=None, max_length=500)
    name: str = Field(default="", max_length=120)
    address: str = Field(default="", max_length=200)


class SettingsUpdate(Strict):
    email: EmailAccount | None = None
    allow_private_network: bool | None = None


class TestEmail(Strict):
    to: str = Field(max_length=200)

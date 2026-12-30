# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Where the app keeps its data and how it was started."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "ZQAutoNXG"
APP_VERSION = "7.0.0"
APP_BRAND = "Powered by ZQ AI LOGIC™"
APP_DESCRIPTION = "Everyday automations that anyone can set up"

GIT_COMMIT = (
    os.getenv("GIT_COMMIT")
    or os.getenv("VERCEL_GIT_COMMIT_SHA")
    or os.getenv("GITHUB_SHA")
    or "unknown"
)


def _default_data_dir() -> Path:
    configured = os.getenv("ZQ_DATA_DIR")
    if configured:
        return Path(configured).expanduser()
    if os.getenv("VERCEL"):
        return Path("/tmp/zqautonxg")
    return Path.home() / "ZQAutoNXG"


@dataclass
class Settings:
    """Settings read once, when the app starts."""

    data_dir: Path = field(default_factory=_default_data_dir)
    # Without an access code the app only answers this same computer.
    access_code: str = field(default_factory=lambda: os.getenv("ZQ_ACCESS_CODE", ""))
    # A serverless copy cannot keep data or run on a schedule, so it is a
    # read-only information page and never an unattended, open automation server.
    hosted_preview: bool = field(default_factory=lambda: bool(os.getenv("VERCEL")))
    background: bool = True

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "zqautonxg.db"

    def prepare(self) -> None:
        """Create the data folders, readable by this user only where possible."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.files_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.data_dir, 0o700)
        except OSError:
            pass

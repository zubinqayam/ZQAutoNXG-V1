# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""ZQAutoNXG: everyday automations that anyone can set up."""

import logging
import sys

__title__ = "ZQAutoNXG"
__version__ = "7.0.0"
__license__ = "Apache License 2.0"
__author__ = "Zubin Qayam"

if sys.version_info < (3, 11):
    raise RuntimeError(
        f"ZQAutoNXG needs Python 3.11 or newer. This is Python {sys.version.split()[0]}."
    )

logging.getLogger("zqautonxg").addHandler(logging.NullHandler())

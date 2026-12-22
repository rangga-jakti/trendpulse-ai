"""Compatibility shim.

The real settings live in trendpulse/settings.py. This module used to
hold a second, diverging copy of the configuration (with a wrong
BASE_DIR), which made it unclear which file a deployment was using.
It now re-exports the canonical settings so anything still pointing
at a top-level ``settings`` module keeps working.
"""
from trendpulse.settings import *  # noqa: F401,F403

"""Vercel entry point.

The Flask app is already stateless per request — /api/planes takes the location
and view cone as query parameters — so it maps onto a serverless function
without changes. Only the writable paths move, via PLANEWATCH_STATE_DIR.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from webapp import app  # noqa: E402,F401  (Vercel looks for `app`)

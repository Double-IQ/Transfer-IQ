"""Enzonic ASGI discovery entry point.

Keep the real application and lifecycle in transferiq.app; this module only
exposes it at the project root for hosts that require main.py:app.
"""
from transferiq.app import app

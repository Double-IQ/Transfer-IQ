"""Enzonic ASGI discovery entry point.

Enzonic requires a FastAPI instance declared directly in main.py.
The actual route handlers and lifecycle remain defined in transferiq.app.
"""
from fastapi import FastAPI

from transferiq.app import app as engine_app

# Preserve the engine's startup/shutdown lifecycle (including the queue worker)
# while exposing its existing routes through a directly declared FastAPI app.
app = FastAPI(lifespan=engine_app.router.lifespan_context)
app.router.routes.extend(engine_app.router.routes)

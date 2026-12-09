"""Enzonic ASGI discovery entry point.

Enzonic detects FastAPI applications from a literal app = FastAPI() declaration.
Keep the real routes and lifecycle in transferiq.app.
"""
from fastapi import FastAPI

from transferiq.app import app as engine_app

# Keep the declaration simple for framework detection, then reuse the engine's
# existing lifecycle and route table without duplicating handlers.
app = FastAPI()
app.router.lifespan_context = engine_app.router.lifespan_context
app.router.routes.extend(engine_app.router.routes)

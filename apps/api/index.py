"""Vercel entrypoint: the Python runtime serves the ASGI object named ``app``."""

from app.main import create_app

app = create_app()

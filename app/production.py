"""Single-origin entry point for the container image."""
import os
from pathlib import Path

from fastapi.staticfiles import StaticFiles

from .auth import configured_token, signing_key
from .main import app


def configure(application, directory: Path):
    if not os.getenv("DATABASE_URL"):
        raise RuntimeError("Set DATABASE_URL to a persistent database.")
    if signing_key() is None and configured_token() is None:
        raise RuntimeError("Set LAB_ACCESS_TOKEN for container deployments.")
    if not (directory / "index.html").is_file():
        raise RuntimeError("Build the dashboard before starting the container.")
    # Mount last so API, docs and health routes retain precedence.
    application.mount("/", StaticFiles(directory=directory, html=True), name="dashboard")


configure(app, Path(__file__).resolve().parents[1] / "static")

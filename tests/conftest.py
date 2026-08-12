"""
Ensures app.db can build an engine at import time during test collection
(it's a module-level engine, matching how it'll run under Cloud Run/uvicorn).
Tests then monkeypatch SessionLocal to point at a fresh in-memory SQLite DB.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

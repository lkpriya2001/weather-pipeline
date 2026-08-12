"""
Database engine/session setup.

Two modes are supported:
1. DATABASE_URL is set (local dev / docker-compose) -> plain SQLAlchemy engine.
2. INSTANCE_CONNECTION_NAME is set (Cloud Run) -> Cloud SQL Python Connector,
   which uses IAM-authenticated, encrypted connections without needing a
   public IP or manually managed SSL certs.
"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import settings

Base = declarative_base()


def _build_engine():
    if settings.DATABASE_URL:
        return create_engine(settings.DATABASE_URL, pool_pre_ping=True, pool_size=5)

    if settings.INSTANCE_CONNECTION_NAME:
        from google.cloud.sql.connector import Connector

        connector = Connector()

        def getconn():
            return connector.connect(
                settings.INSTANCE_CONNECTION_NAME,
                "pg8000",
                user=settings.DB_USER,
                password=settings.DB_PASS,
                db=settings.DB_NAME,
            )

        return create_engine(
            "postgresql+pg8000://",
            creator=getconn,
            pool_pre_ping=True,
            pool_size=5,
        )

    raise RuntimeError(
        "No database configuration found. Set DATABASE_URL (local) or "
        "INSTANCE_CONNECTION_NAME + DB_USER/DB_PASS/DB_NAME (Cloud SQL)."
    )


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

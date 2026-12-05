"""Vaibhav opens Postgres with DATABASE_URL from the environment."""

from .config import settings


def connect():
    raise NotImplementedError("Vaibhav: psycopg.connect(settings.database_url)")


def database_url() -> str:
    return settings.database_url

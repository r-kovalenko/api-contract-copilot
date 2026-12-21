import os
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from sqlalchemy import URL, Engine, create_engine, event, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session

from app.deployment import deployed, valid_database_host


def database_url() -> URL:
    """Read server-only settings without including credentials in validation errors."""
    value = os.environ.get("DATABASE_URL")
    require_secret = deployed()
    try:
        if value:
            url = make_url(value)
            if require_secret and (
                not (url.username or "").strip()
                or not (url.password or "").strip()
                or not (url.database or "").strip()
                or {"user", "password", "passfile", "dbname", "port"}.intersection(url.query)
            ):
                raise ValueError("Invalid database secret")
        elif require_secret:
            raise ValueError("Missing database secret")
        elif os.environ.get("PGHOST") and os.environ.get("POSTGRES_PASSWORD"):
            url = URL.create(
                "postgresql+psycopg",
                username=os.environ.get("POSTGRES_USER", "copilot"),
                password=os.environ["POSTGRES_PASSWORD"],
                host=os.environ["PGHOST"],
                port=int(os.environ.get("PGPORT", "5432")),
                database=os.environ.get("POSTGRES_DB", "copilot"),
            )
        else:
            raise ValueError("Database configuration is missing")
        if url.drivername not in {"postgresql", "postgresql+psycopg"} or not url.database:
            raise ValueError("Unsupported database URL")
        return url.set(drivername="postgresql+psycopg")
    except (ArgumentError, ValueError, TypeError):
        if require_secret:
            raise ValueError("Configure a complete PostgreSQL DATABASE_URL secret") from None
        raise ValueError(
            "Configure a valid PostgreSQL DATABASE_URL or Compose database settings"
        ) from None


def create_database_engine(url: URL) -> Engine:
    connect_args = {"connect_timeout": 3, "options": "-c statement_timeout=3000"}
    if deployed():
        try:
            ca = Path(os.environ.get("COPILOT_DB_CA_FILE", ""))
            if (
                not ca.is_absolute()
                or not ca.is_file()
                or not valid_database_host(url.host)
                or (url.port is not None and not 1 <= url.port <= 65535)
            ):
                raise ValueError("Missing TLS configuration")
            # Reject malformed bundles before creating a connection pool.
            ssl.create_default_context(cafile=str(ca))
            if url.query.get("sslmode", "verify-full") != "verify-full":
                raise ValueError("TLS downgrade")
            # libpq host/service overrides could bypass hostname verification intent.
            if any(key in url.query for key in ("host", "hostaddr", "service", "servicefile")):
                raise ValueError("Unsupported connection override")
            connect_args.update(sslmode="verify-full", sslrootcert=str(ca), gssencmode="disable")
        except (OSError, ValueError, ssl.SSLError):
            raise ValueError(
                "Configure verified database TLS and an absolute valid CA bundle"
            ) from None
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=0,
        pool_timeout=3,
        hide_parameters=True,
        connect_args=connect_args,
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_database_engine(database_url())


@contextmanager
def session_scope(engine: Engine) -> Iterator[Session]:
    """Commit successful service work; roll back failed work and always close."""
    with Session(engine) as session, session.begin():
        from app.db.event_log import capture, publish

        event.listen(session, "before_flush", capture)
        event.listen(session, "after_flush_postexec", publish)
        yield session

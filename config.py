"""Runtime configuration, read from environment variables and validated.

Error messages never echo configuration values, because DATABASE_URL
normally contains a password.
"""

import os

from psycopg.conninfo import conninfo_to_dict

DEFAULT_CONNECT_TIMEOUT_SECONDS = 5
MAX_CONNECT_TIMEOUT_SECONDS = 60


class ConfigurationError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


def get_database_url() -> str:
    """Return the PostgreSQL connection string from DATABASE_URL."""
    value = os.environ.get("DATABASE_URL", "").strip()

    if not value:
        raise ConfigurationError(
            "DATABASE_URL is not set. See .env.example for the "
            "expected format."
        )

    try:
        conninfo_to_dict(value)
    except Exception as error:
        raise ConfigurationError(
            "DATABASE_URL is not a valid PostgreSQL connection string."
        ) from error

    return value


def get_connect_timeout() -> int:
    """Return the database connect timeout in seconds (default 5)."""
    raw = os.environ.get("DB_CONNECT_TIMEOUT_SECONDS")

    if raw is None or not raw.strip():
        return DEFAULT_CONNECT_TIMEOUT_SECONDS

    try:
        timeout = int(raw)
    except ValueError as error:
        raise ConfigurationError(
            "DB_CONNECT_TIMEOUT_SECONDS must be an integer."
        ) from error

    if not 1 <= timeout <= MAX_CONNECT_TIMEOUT_SECONDS:
        raise ConfigurationError(
            "DB_CONNECT_TIMEOUT_SECONDS must be between 1 and "
            f"{MAX_CONNECT_TIMEOUT_SECONDS}."
        )

    return timeout

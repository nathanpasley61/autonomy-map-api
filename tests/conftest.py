"""Shared fixtures.

Test isolation
--------------
Database tests never touch the application database. A session-scoped
fixture creates a dedicated database (``autonomy_test``) on the same
PostgreSQL server, applies ``init.sql`` to it, and drops it at the end.
Per-test cleanup only truncates the table inside that dedicated database.

The server to use comes from TEST_DATABASE_ADMIN_URL, or else from
DATABASE_URL. Only the host and credentials are used; the database name
is always replaced. The role needs CREATEDB and permission to create the
PostGIS extension (the compose ``autonomy`` role does).

Every test starts with DATABASE_URL removed from the environment, so a
test that forgets to request the ``db`` fixture fails loudly instead of
silently reaching a real database.
"""

import os
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from main import app

TEST_DB_NAME = "autonomy_test"
TEST_DB_MARKER = "created-by-autonomy-map-api-tests"
INIT_SQL = Path(__file__).resolve().parent.parent / "init.sql"

# Captured at import time, before any fixture removes DATABASE_URL.
SERVER_URL = os.environ.get("TEST_DATABASE_ADMIN_URL") or os.environ.get(
    "DATABASE_URL"
)


def _maintenance_url() -> str:
    return make_conninfo(SERVER_URL, dbname="postgres")


def _test_db_url() -> str:
    return make_conninfo(SERVER_URL, dbname=TEST_DB_NAME)


@pytest.fixture(autouse=True)
def _no_database_by_default(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DB_CONNECT_TIMEOUT_SECONDS", raising=False)


@pytest.fixture(scope="session")
def test_db_url():
    """Create the dedicated test database once per run."""
    if not SERVER_URL:
        pytest.fail(
            "Database tests need a PostgreSQL server. Set DATABASE_URL "
            "(or TEST_DATABASE_ADMIN_URL); see .env.example.",
            pytrace=False,
        )

    if conninfo_to_dict(SERVER_URL).get("dbname") == TEST_DB_NAME:
        pytest.fail(
            f"Refusing to run: the configured database is named "
            f"'{TEST_DB_NAME}', which this suite creates and drops. "
            "Rename it.",
            pytrace=False,
        )

    try:
        admin = psycopg.connect(
            _maintenance_url(), autocommit=True, connect_timeout=5
        )
    except psycopg.OperationalError:
        pytest.fail(
            "Could not connect to PostgreSQL using DATABASE_URL / "
            "TEST_DATABASE_ADMIN_URL. Is the database running?",
            pytrace=False,
        )

    with admin:
        existing = admin.execute(
            "SELECT shobj_description(oid, 'pg_database') "
            "FROM pg_database WHERE datname = %s",
            (TEST_DB_NAME,),
        ).fetchone()

        if existing is not None:
            if existing[0] != TEST_DB_MARKER:
                pytest.fail(
                    f"A database named '{TEST_DB_NAME}' exists but was "
                    "not created by this test suite; not touching it.",
                    pytrace=False,
                )
            admin.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
                    sql.Identifier(TEST_DB_NAME)
                )
            )

        admin.execute(
            sql.SQL("CREATE DATABASE {}").format(
                sql.Identifier(TEST_DB_NAME)
            )
        )
        admin.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(TEST_DB_NAME), sql.Literal(TEST_DB_MARKER)
            )
        )

    url = _test_db_url()

    with psycopg.connect(url) as conn:
        conn.execute(INIT_SQL.read_text())

    yield url

    with psycopg.connect(
        _maintenance_url(), autocommit=True, connect_timeout=5
    ) as admin:
        admin.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                sql.Identifier(TEST_DB_NAME)
            )
        )


@pytest.fixture
def db(test_db_url, monkeypatch):
    """Point the app at the test database with an empty table."""
    monkeypatch.setenv("DATABASE_URL", test_db_url)

    with psycopg.connect(test_db_url) as conn:
        current = conn.execute("SELECT current_database()").fetchone()[0]
        assert current == TEST_DB_NAME, "refusing to truncate a non-test DB"
        conn.execute(
            "TRUNCATE vehicle_observations RESTART IDENTITY"
        )

    return SimpleNamespace(url=test_db_url)


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def insert_point(db):
    """Insert an observation at an exact distance/bearing from a point.

    Uses PostGIS to place the point so tests do not depend on the
    application's own SQL. Returns (id, distance_m) where distance_m is
    PostGIS's own measurement from the origin.
    """

    def _insert(
        vehicle_id,
        origin_lat,
        origin_lon,
        distance_m,
        bearing_deg=0,
        speed_mps=1.0,
    ):
        with psycopg.connect(db.url) as conn:
            row = conn.execute(
                """
                WITH origin AS (
                    SELECT ST_SetSRID(
                        ST_MakePoint(%(lon)s, %(lat)s), 4326
                    )::geography AS g
                ),
                target AS (
                    SELECT ST_Project(
                        origin.g,
                        %(dist)s,
                        radians(%(bearing)s)
                    )::geometry AS geom, origin.g AS og
                    FROM origin
                ),
                ins AS (
                    INSERT INTO vehicle_observations
                        (vehicle_id, speed_mps, location)
                    SELECT %(vid)s, %(speed)s, ST_SetSRID(geom, 4326)
                    FROM target
                    RETURNING id, location
                )
                SELECT ins.id,
                       ST_Distance(ins.location::geography, target.og)
                FROM ins, target
                """,
                {
                    "lat": origin_lat,
                    "lon": origin_lon,
                    "dist": distance_m,
                    "bearing": bearing_deg,
                    "vid": vehicle_id,
                    "speed": speed_mps,
                },
            ).fetchone()
        return row[0], row[1]

    return _insert


@pytest.fixture
def insert_raw(db):
    """Insert an observation at explicit coordinates; returns its id."""

    def _insert(vehicle_id, lat, lon, speed_mps=1.0):
        with psycopg.connect(db.url) as conn:
            return conn.execute(
                """
                INSERT INTO vehicle_observations
                    (vehicle_id, speed_mps, location)
                VALUES (%s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
                RETURNING id
                """,
                (vehicle_id, speed_mps, lon, lat),
            ).fetchone()[0]

    return _insert

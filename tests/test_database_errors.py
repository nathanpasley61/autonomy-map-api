import psycopg
import pytest
from psycopg.conninfo import make_conninfo

import database
from conftest import SERVER_URL

UNREACHABLE_URL = "postgresql://appuser:secretpw@127.0.0.1:1/autonomy_db"

DB_ENDPOINTS = [
    ("get", "/observations/AV-1", None),
    ("get", "/observations/nearby?latitude=30&longitude=-97&radius_m=100", None),
    (
        "post",
        "/observations",
        {
            "vehicle_id": "AV-1",
            "latitude": 30.0,
            "longitude": -97.0,
            "speed_mps": 1.0,
        },
    ),
    ("get", "/health/ready", None),
]


def call(client, method, url, body):
    if method == "post":
        return client.post(url, json=body)
    return client.get(url)


# --- connectivity failures -> 503 ----------------------------------------

@pytest.mark.parametrize("method,url,body", DB_ENDPOINTS)
def test_unreachable_database_returns_503_without_internals(
    client, monkeypatch, method, url, body
):
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_URL)

    response = call(client, method, url, body)

    assert response.status_code == 503
    assert response.json() == {"detail": "Database temporarily unavailable"}
    for leaked in ("secretpw", "appuser", "127.0.0.1", "psycopg", "refused"):
        assert leaked not in response.text


def test_liveness_endpoint_does_not_depend_on_the_database(
    client, monkeypatch
):
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_URL)
    assert client.get("/health").status_code == 200


def test_connectivity_failure_raises_unavailable_error(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", UNREACHABLE_URL)
    with pytest.raises(database.DatabaseUnavailableError):
        database.check_connection()


# --- SQL / programming failures -> 500 -----------------------------------

@pytest.fixture
def server_without_schema(db, monkeypatch):
    """A reachable database that lacks the application table."""
    url = make_conninfo(SERVER_URL, dbname="postgres")
    with psycopg.connect(url) as conn:
        has_table = conn.execute(
            "SELECT to_regclass('public.vehicle_observations')"
        ).fetchone()[0]
    if has_table is not None:
        pytest.skip("maintenance database unexpectedly has the table")
    monkeypatch.setenv("DATABASE_URL", url)


def test_missing_table_is_a_query_error_not_an_outage(server_without_schema):
    with pytest.raises(database.DatabaseQueryError):
        database.get_vehicle_observations("AV-1")


@pytest.mark.parametrize("method,url,body", DB_ENDPOINTS[:3])
def test_sql_failure_returns_generic_500(
    client, server_without_schema, method, url, body
):
    response = call(client, method, url, body)

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    for leaked in ("vehicle_observations", "relation", "psycopg", "SELECT"):
        assert leaked not in response.text


def test_readiness_stays_ready_when_only_the_schema_is_missing(
    client, server_without_schema
):
    # SELECT 1 needs no table, so this checks connectivity only.
    assert client.get("/health/ready").status_code == 200

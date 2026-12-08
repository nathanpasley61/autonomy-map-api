"""PostgreSQL/PostGIS data access.

Every function opens a short-lived connection. The connection context
manager commits on success and rolls back if an exception escapes, so
each call is a single atomic transaction.

Database errors are translated into two application exceptions so the
API layer can respond correctly without leaking internals:

* DatabaseUnavailableError - the server could not be reached, or the
  connection was lost (operational/interface errors). Maps to HTTP 503.
* DatabaseQueryError - the server was reached but the statement failed
  (bad SQL, constraint violation, missing table). This indicates a bug
  or data problem, not an outage. Maps to HTTP 500.
"""

import logging
from contextlib import contextmanager

import psycopg

from config import ConfigurationError, get_connect_timeout, get_database_url

logger = logging.getLogger(__name__)


class DatabaseUnavailableError(Exception):
    """The database could not be reached or the connection dropped."""


class DatabaseQueryError(Exception):
    """The database rejected or failed to execute a statement."""


@contextmanager
def _cursor():
    """Yield a cursor inside a transaction, translating psycopg errors."""
    try:
        with psycopg.connect(
            get_database_url(),
            connect_timeout=get_connect_timeout(),
        ) as conn:
            with conn.cursor() as cursor:
                yield cursor
    except ConfigurationError:
        raise
    except (psycopg.OperationalError, psycopg.InterfaceError) as error:
        logger.error(
            "Database unavailable (%s): %s",
            type(error).__name__,
            error,
        )
        raise DatabaseUnavailableError from error
    except psycopg.Error as error:
        logger.exception("Database query failed (%s)", type(error).__name__)
        raise DatabaseQueryError from error


def check_connection():
    """Run a trivial query to confirm the database is reachable."""
    with _cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()


def count_observations():
    with _cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM vehicle_observations")
        return cursor.fetchone()[0]


def get_vehicle_observations(vehicle_id):
    """Return (vehicle_id, speed_mps) rows for one vehicle, oldest first.

    The vehicle_id filter is served by idx_vehicle_observations_vehicle_id.
    """
    with _cursor() as cursor:
        cursor.execute(
            """
            SELECT vehicle_id, speed_mps
            FROM vehicle_observations
            WHERE vehicle_id = %s
            ORDER BY id
            """,
            (vehicle_id,),
        )
        return cursor.fetchall()


def insert_observation(observation):
    with _cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO vehicle_observations
                (vehicle_id, speed_mps, location)
            VALUES
                (%s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
            RETURNING id
            """,
            (
                observation.vehicle_id,
                observation.speed_mps,
                observation.longitude,
                observation.latitude,
            ),
        )
        return cursor.fetchone()[0]


def get_nearby_observations(latitude, longitude, radius_m, limit):
    """Return up to `limit` observations within `radius_m` meters.

    The ::geography cast makes ST_DWithin and ST_Distance operate in
    meters on the WGS84 spheroid, and lets the planner use the GiST index
    on (location::geography). Results are ordered by distance, then id,
    so the output is deterministic even for identical locations.

    One extra row is fetched so the caller can tell whether the result
    was truncated by the limit.

    Returns (observations, truncated).
    """
    with _cursor() as cursor:
        cursor.execute(
            """
            SELECT
                id,
                vehicle_id,
                speed_mps,
                ST_Y(location) AS latitude,
                ST_X(location) AS longitude,
                ST_Distance(
                    location::geography,
                    ST_SetSRID(
                        ST_MakePoint(%(lon)s, %(lat)s), 4326
                    )::geography
                ) AS distance_m
            FROM vehicle_observations
            WHERE ST_DWithin(
                location::geography,
                ST_SetSRID(
                    ST_MakePoint(%(lon)s, %(lat)s), 4326
                )::geography,
                %(radius)s
            )
            ORDER BY distance_m, id
            LIMIT %(fetch_limit)s
            """,
            {
                "lon": longitude,
                "lat": latitude,
                "radius": radius_m,
                "fetch_limit": limit + 1,
            },
        )
        rows = cursor.fetchall()

    truncated = len(rows) > limit

    observations = [
        {
            "id": row[0],
            "vehicle_id": row[1],
            "speed_mps": row[2],
            "latitude": row[3],
            "longitude": row[4],
            "distance_m": row[5],
        }
        for row in rows[:limit]
    ]

    return observations, truncated

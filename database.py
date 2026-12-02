
import os
import psycopg


def get_connection():
    return psycopg.connect(os.environ["DATABASE_URL"])


def count_observations():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM vehicle_observations"
            )
            return cursor.fetchone()[0]


def get_vehicle_observations(vehicle_id):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT vehicle_id, speed_mps
                FROM vehicle_observations
                WHERE vehicle_id = %s
                ORDER BY id
                """,
                (vehicle_id,)
            )

            return cursor.fetchall()


def insert_observation(observation):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO vehicle_observations
                    (vehicle_id, speed_mps, location)
                VALUES
                    (
                        %s,
                        %s,
                        ST_SetSRID(
                            ST_MakePoint(%s, %s),
                            4326
                        )
                    )
                RETURNING id
                """,
                (
                    observation.vehicle_id,
                    observation.speed_mps,
                    observation.longitude,
                    observation.latitude
                )
            )

            new_id = cursor.fetchone()[0]

            return new_id

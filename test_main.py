
from fastapi.testclient import TestClient
from main import app
from database import get_connection


client = TestClient(app)


def test_health_check():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_valid_route():
    response = client.get(
    "/route",
    params={"start": "A", "destination": "D"}
    )

    assert response.status_code == 200
    assert response.json()["path"] == ["A", "B", "D"]


def test_invalid_node():
    response = client.get(
    "/route",
    params={"start": "X", "destination": "D"}
    )

    assert response.status_code == 400


def test_unreachable_route():
    response = client.get(
    "/route",
    params={"start": "D", "destination": "A"}
    )

    assert response.status_code == 404


def test_valid_observation():
    response = client.post(
    "/observations",
    json={
        "vehicle_id": "AV-001",
        "latitude": 30.2672,
        "longitude": -97.7431,
        "speed_mps": 12.5
    }
    )

    assert response.status_code == 201
    assert response.json()["message"] == "Observation stored"


def test_invalid_latitude():
    response = client.post(
    "/observations",
    json={
        "vehicle_id": "AV-001",
        "latitude": 250.2672,
        "longitude": -97.7431,
        "speed_mps": 12.5
    }
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "latitude"]

def test_negative_speed():
    response = client.post(
    "/observations",
    json={
        "vehicle_id": "AV-001",
        "latitude": 30.2672,
        "longitude": -97.7431,
        "speed_mps": -5
    }
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "speed_mps"]


def test_post_observation_persists():
    payload = {
        "vehicle_id": "AV-TEST-999",
        "latitude": 30.2672,
        "longitude": -97.7431,
        "speed_mps": 12.5
    }

    created_id = None

    try:
        # 1. Submit an observation through the API
        response = client.post("/observations", json=payload)

        assert response.status_code == 201

        created_id = response.json()["id"]

        # 2. Verify the record exists in PostgreSQL
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT vehicle_id, speed_mps
                    FROM vehicle_observations
                    WHERE id = %s
                    """,
                    (created_id,)
                )

                row = cursor.fetchone()

        assert row == ("AV-TEST-999", 12.5)

    finally:
        # 3. Clean up our test record
        if created_id is not None:
            with get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        DELETE FROM vehicle_observations
                        WHERE id = %s
                        """,
                        (created_id,)
                    )

def test_nearby_observations():
    response = client.get(
        "/observations/nearby",
        params={
            "latitude": 30.2672,
            "longitude": -97.7431,
            "radius_m": 500
        }
    )

    assert response.status_code == 200
    assert "count" in response.json()
    assert "observations" in response.json()


def test_nearby_invalid_radius():
    response = client.get(
        "/observations/nearby",
        params={
            "latitude": 30.2672,
            "longitude": -97.7431,
            "radius_m": -100
        }
    )

    assert response.status_code == 422

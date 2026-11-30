
from fastapi.testclient import TestClient
from main import app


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

    assert response.status_code == 200
    assert response.json()["message"] == "Observation accepted"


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

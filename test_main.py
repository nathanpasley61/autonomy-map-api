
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

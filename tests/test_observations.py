from types import SimpleNamespace

import psycopg
import pytest

from database import (
    DatabaseQueryError,
    count_observations,
    insert_observation,
)

AUSTIN = {"latitude": 30.2672, "longitude": -97.7431}


def payload(**overrides):
    body = {"vehicle_id": "AV-001", "speed_mps": 12.5, **AUSTIN}
    body.update(overrides)
    return body


# --- health ---------------------------------------------------------------

def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_readiness_when_database_is_up(client, db):
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


# --- routing endpoint -----------------------------------------------------

def test_route_endpoint_valid(client):
    response = client.get("/route", params={"start": "A", "destination": "D"})
    assert response.status_code == 200
    assert response.json()["path"] == ["A", "B", "D"]


def test_route_endpoint_unknown_node_is_400(client):
    response = client.get("/route", params={"start": "X", "destination": "D"})
    assert response.status_code == 400


def test_route_endpoint_unreachable_is_404(client):
    response = client.get("/route", params={"start": "D", "destination": "A"})
    assert response.status_code == 404


# --- creating observations ------------------------------------------------

def test_valid_observation_is_persisted_with_correct_geometry(client, db):
    response = client.post("/observations", json=payload())

    assert response.status_code == 201
    body = response.json()
    assert body["message"] == "Observation stored"

    with psycopg.connect(db.url) as conn:
        row = conn.execute(
            """
            SELECT vehicle_id, speed_mps, ST_SRID(location),
                   ST_X(location), ST_Y(location)
            FROM vehicle_observations WHERE id = %s
            """,
            (body["id"],),
        ).fetchone()

    assert row[0:3] == ("AV-001", 12.5, 4326)
    # Longitude is X and latitude is Y: a swapped pair would fail here.
    assert row[3] == pytest.approx(-97.7431)
    assert row[4] == pytest.approx(30.2672)


def test_vehicle_id_whitespace_is_stripped(client, db):
    response = client.post("/observations", json=payload(vehicle_id="  AV-7 "))
    assert response.status_code == 201
    assert response.json()["observation"]["vehicle_id"] == "AV-7"


@pytest.mark.parametrize("lat", [90, -90, 0])
@pytest.mark.parametrize("lon", [180, -180, 0])
def test_extreme_valid_coordinates_are_accepted(client, db, lat, lon):
    response = client.post(
        "/observations",
        json=payload(latitude=lat, longitude=lon, speed_mps=0),
    )
    assert response.status_code == 201


@pytest.mark.parametrize(
    "field,value",
    [
        ("latitude", 90.0001),
        ("latitude", -90.0001),
        ("latitude", 250.2672),
        ("longitude", 180.0001),
        ("longitude", -180.0001),
        ("speed_mps", -5),
        ("speed_mps", -0.0001),
        ("vehicle_id", ""),
        ("vehicle_id", "   "),
        ("vehicle_id", "x" * 65),
        ("latitude", "north"),
        ("speed_mps", None),
    ],
)
def test_invalid_observation_is_rejected_with_422(client, field, value):
    response = client.post("/observations", json=payload(**{field: value}))

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
@pytest.mark.parametrize("field", ["latitude", "longitude", "speed_mps"])
def test_non_finite_numbers_are_rejected(client, field, literal):
    fields = {
        "vehicle_id": '"AV-1"',
        "latitude": "30.0",
        "longitude": "-97.0",
        "speed_mps": "1.0",
    }
    fields[field] = literal  # NaN/Infinity are not valid strict JSON
    body = "{" + ", ".join(f'"{k}": {v}' for k, v in fields.items()) + "}"

    response = client.post(
        "/observations",
        content=body,
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]


@pytest.mark.parametrize("missing", ["vehicle_id", "latitude", "longitude", "speed_mps"])
def test_missing_field_is_rejected(client, missing):
    body = payload()
    del body[missing]
    response = client.post("/observations", json=body)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", missing]


# --- reading a vehicle's observations ------------------------------------

def test_get_vehicle_observations_filters_and_orders(client, db, insert_raw):
    first = insert_raw("AV-1", 30.0, -97.0, speed_mps=1.0)
    insert_raw("AV-2", 30.0, -97.0, speed_mps=9.0)
    second = insert_raw("AV-1", 30.1, -97.1, speed_mps=2.0)
    assert first < second

    response = client.get("/observations/AV-1")

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    assert [o["speed_mps"] for o in body["observations"]] == [1.0, 2.0]
    assert {o["vehicle_id"] for o in body["observations"]} == {"AV-1"}


def test_get_unknown_vehicle_returns_empty_result(client, db):
    response = client.get("/observations/NO-SUCH-VEHICLE")
    assert response.status_code == 200
    assert response.json()["count"] == 0
    assert response.json()["observations"] == []


def test_get_blank_vehicle_id_in_path_is_rejected(client, db):
    response = client.get("/observations/%20")
    assert response.status_code == 422


def test_get_vehicle_id_in_path_is_stripped_like_on_write(
    client, db, insert_raw
):
    insert_raw("AV-9", 30.0, -97.0)
    response = client.get("/observations/%20AV-9%20")
    assert response.status_code == 200
    assert response.json()["vehicle_id"] == "AV-9"
    assert response.json()["count"] == 1


def test_get_overlong_vehicle_id_in_path_is_rejected(client, db):
    response = client.get("/observations/" + "x" * 65)
    assert response.status_code == 422


def test_empty_vehicle_id_path_does_not_resolve_to_a_vehicle(client, db):
    response = client.get("/observations/")
    assert response.status_code in (404, 405)


# --- transactional behavior ----------------------------------------------

def test_failed_insert_is_rolled_back_and_classified_as_query_error(db):
    assert count_observations() == 0

    # Bypass request validation to hit the database CHECK (speed >= 0).
    bad = SimpleNamespace(
        vehicle_id="AV-BAD", speed_mps=-1.0, latitude=30.0, longitude=-97.0
    )

    with pytest.raises(DatabaseQueryError):
        insert_observation(bad)

    assert count_observations() == 0


def test_committed_insert_is_visible_to_other_connections(client, db):
    response = client.post("/observations", json=payload(vehicle_id="AV-TX"))
    assert response.status_code == 201

    with psycopg.connect(db.url) as other_connection:
        count = other_connection.execute(
            "SELECT count(*) FROM vehicle_observations "
            "WHERE vehicle_id = 'AV-TX'"
        ).fetchone()[0]

    assert count == 1

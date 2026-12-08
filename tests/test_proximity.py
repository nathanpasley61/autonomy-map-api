import psycopg
import pytest

AUSTIN_LAT, AUSTIN_LON = 30.2672, -97.7431


def nearby(client, lat=AUSTIN_LAT, lon=AUSTIN_LON, radius=500, **extra):
    params = {"latitude": lat, "longitude": lon, "radius_m": radius}
    params.update(extra)
    return client.get("/observations/nearby", params=params)


# --- inside / outside the radius -----------------------------------------

def test_points_inside_are_returned_and_outside_are_not(
    client, insert_point
):
    inside_near, d_near = insert_point("IN-1", AUSTIN_LAT, AUSTIN_LON, 100)
    inside_far, d_far = insert_point("IN-2", AUSTIN_LAT, AUSTIN_LON, 400, 90)
    insert_point("OUT-1", AUSTIN_LAT, AUSTIN_LON, 600, 180)
    insert_point("OUT-2", AUSTIN_LAT, AUSTIN_LON, 5000, 270)

    response = nearby(client, radius=500)

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    assert body["truncated"] is False
    assert [o["id"] for o in body["observations"]] == [inside_near, inside_far]
    assert body["observations"][0]["distance_m"] == pytest.approx(d_near)
    assert body["observations"][1]["distance_m"] == pytest.approx(d_far)


def test_radius_boundary_is_respected_at_half_a_meter(client, insert_point):
    _, distance = insert_point("EDGE", AUSTIN_LAT, AUSTIN_LON, 250, 45)

    assert nearby(client, radius=distance + 0.5).json()["count"] == 1
    assert nearby(client, radius=distance - 0.5).json()["count"] == 0


def test_empty_result(client, db):
    body = nearby(client).json()
    assert body["count"] == 0
    assert body["observations"] == []
    assert body["truncated"] is False


def test_distance_is_in_meters_not_degrees(client, insert_raw):
    # 0.001 degrees of longitude is about 111 m at the equator but only
    # about 56 m at 60 degrees north. A planar-degrees query could not
    # tell these apart; a geography (meters) query can.
    insert_raw("EQUATOR", 0.0, 0.001)
    insert_raw("SIXTY-N", 60.0, 0.001)

    at_equator = nearby(client, lat=0.0, lon=0.0, radius=80).json()
    at_sixty = nearby(client, lat=60.0, lon=0.0, radius=80).json()

    assert at_equator["count"] == 0  # about 111 m away
    assert at_sixty["count"] == 1  # about 56 m away
    assert at_sixty["observations"][0]["distance_m"] == pytest.approx(
        55.7, abs=1.0
    )


def test_search_across_the_antimeridian(client, insert_raw):
    insert_raw("EAST", 0.0, 179.9999)  # about 11 m from the 180 meridian

    body = nearby(client, lat=0.0, lon=-179.9999, radius=100).json()

    assert body["count"] == 1
    assert body["observations"][0]["distance_m"] == pytest.approx(22, abs=2)


@pytest.mark.parametrize("lat,lon", [(90, 0), (-90, 0), (0, 180), (0, -180)])
def test_extreme_valid_coordinates_are_accepted(client, db, lat, lon):
    assert nearby(client, lat=lat, lon=lon, radius=1000).status_code == 200


# --- invalid coordinates --------------------------------------------------

@pytest.mark.parametrize(
    "lat,lon",
    [
        (90.0001, 0),
        (-90.0001, 0),
        (0, 180.0001),
        (0, -180.0001),
        ("north", 0),
        (0, "west"),
        ("nan", 0),
        (0, "inf"),
    ],
)
def test_invalid_coordinates_are_rejected(client, lat, lon):
    assert nearby(client, lat=lat, lon=lon).status_code == 422


@pytest.mark.parametrize("missing", ["latitude", "longitude", "radius_m"])
def test_missing_parameters_are_rejected(client, missing):
    params = {"latitude": 1, "longitude": 1, "radius_m": 10}
    del params[missing]
    assert client.get("/observations/nearby", params=params).status_code == 422


# --- radius limits --------------------------------------------------------

def test_maximum_radius_is_accepted(client, db):
    assert nearby(client, radius=100000).status_code == 200


@pytest.mark.parametrize(
    "radius", [100000.01, 100001, 1e9, 0, -100, "abc", "nan", "inf"]
)
def test_excessive_or_invalid_radius_is_rejected(client, radius):
    assert nearby(client, radius=radius).status_code == 422


# --- result limits and ordering ------------------------------------------

def test_limit_truncates_to_the_nearest_results(client, insert_point):
    ids = [
        insert_point(f"V{i}", AUSTIN_LAT, AUSTIN_LON, d)[0]
        for i, d in enumerate([50, 100, 150, 200, 250])
    ]

    body = nearby(client, radius=1000, limit=3).json()

    assert body["count"] == 3
    assert body["limit"] == 3
    assert body["truncated"] is True
    assert [o["id"] for o in body["observations"]] == ids[:3]


def test_limit_equal_to_result_size_is_not_truncated(client, insert_point):
    for i, d in enumerate([50, 100, 150]):
        insert_point(f"V{i}", AUSTIN_LAT, AUSTIN_LON, d)

    body = nearby(client, radius=1000, limit=3).json()

    assert body["count"] == 3
    assert body["truncated"] is False


def test_default_limit_is_100(client, db):
    assert nearby(client).json()["limit"] == 100


def test_maximum_limit_is_accepted(client, db):
    assert nearby(client, limit=1000).status_code == 200


@pytest.mark.parametrize("limit", [0, -1, 1001, "abc", 1.5])
def test_invalid_limit_is_rejected(client, limit):
    assert nearby(client, limit=limit).status_code == 422


def scramble_physical_order(db, ids):
    """Make index/heap order differ from id order for the given rows.

    Changing an indexed column forces PostgreSQL to write a new tuple and
    new index entries (a non-HOT update), so the first rows are returned
    last by a scan. Changing the value back leaves the data as it was.
    Without this, tied rows happen to come back in insertion (= id) order
    and a missing tie-breaker would go unnoticed.
    """
    with psycopg.connect(db.url) as conn:
        for row_id in ids[:2]:
            conn.execute(
                "UPDATE vehicle_observations "
                "SET vehicle_id = vehicle_id || '-tmp' WHERE id = %s",
                (row_id,),
            )
            conn.execute(
                "UPDATE vehicle_observations "
                "SET vehicle_id = left(vehicle_id, -4) WHERE id = %s",
                (row_id,),
            )


def test_ties_are_ordered_by_id_and_stable_across_calls(
    client, db, insert_raw
):
    ids = [insert_raw(f"TIE-{i}", AUSTIN_LAT, AUSTIN_LON) for i in range(6)]
    scramble_physical_order(db, ids)

    results = [
        [o["id"] for o in nearby(client, radius=100).json()["observations"]]
        for _ in range(3)
    ]

    assert results == [ids, ids, ids]


def test_limit_applies_deterministically_to_ties(client, db, insert_raw):
    ids = [insert_raw(f"TIE-{i}", AUSTIN_LAT, AUSTIN_LON) for i in range(6)]
    scramble_physical_order(db, ids)

    body = nearby(client, radius=100, limit=2).json()

    assert [o["id"] for o in body["observations"]] == ids[:2]
    assert body["truncated"] is True


# --- route ordering -------------------------------------------------------

def test_nearby_is_not_captured_by_the_vehicle_id_route(client, db):
    response = nearby(client)
    assert response.status_code == 200
    assert "observations" in response.json()
    assert "vehicle_id" not in response.json()

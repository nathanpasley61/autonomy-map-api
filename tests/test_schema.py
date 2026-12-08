import psycopg

from conftest import INIT_SQL


def indexes(conn):
    return dict(
        conn.execute(
            "SELECT indexname, indexdef FROM pg_indexes "
            "WHERE tablename = 'vehicle_observations'"
        ).fetchall()
    )


def test_expected_indexes_exist(db):
    with psycopg.connect(db.url) as conn:
        found = indexes(conn)

    assert "USING gist" in found["idx_vehicle_observations_location_geog"]
    assert "(location)::geography" in found[
        "idx_vehicle_observations_location_geog"
    ]
    vehicle_index = found["idx_vehicle_observations_vehicle_id"]
    assert "USING btree (vehicle_id)" in vehicle_index


def test_init_sql_is_idempotent_and_preserves_data(db, insert_raw):
    insert_raw("AV-KEEP", 30.0, -97.0)

    with psycopg.connect(db.url) as conn:
        conn.execute(INIT_SQL.read_text())
        conn.execute(INIT_SQL.read_text())
        count = conn.execute(
            "SELECT count(*) FROM vehicle_observations"
        ).fetchone()[0]

    assert count == 1


def explain(conn, query):
    # An empty table makes the planner prefer a sequential scan, so it is
    # disabled to show each index is usable for the query. Plans at scale
    # are discussed in the README.
    conn.execute("SET LOCAL enable_seqscan = off")
    return "\n".join(row[0] for row in conn.execute("EXPLAIN " + query))


def test_vehicle_lookup_can_use_the_btree_index(db):
    with psycopg.connect(db.url) as conn:
        plan = explain(
            conn,
            "SELECT vehicle_id, speed_mps FROM vehicle_observations "
            "WHERE vehicle_id = 'AV-1' ORDER BY id",
        )

    assert "idx_vehicle_observations_vehicle_id" in plan


def test_proximity_query_can_use_the_gist_index(db):
    with psycopg.connect(db.url) as conn:
        plan = explain(
            conn,
            "SELECT id FROM vehicle_observations WHERE ST_DWithin("
            "location::geography, "
            "ST_SetSRID(ST_MakePoint(-97.7431, 30.2672), 4326)::geography, "
            "500)",
        )

    assert "idx_vehicle_observations_location_geog" in plan

-- Schema for the Autonomy Map API.
--
-- Idempotent: every statement uses IF NOT EXISTS, so this file is safe to
-- re-run against an existing database (for example to add a newer index to
-- a volume created by an earlier version). It never drops or alters data.
-- On first start the postgis/postgis image runs it automatically from
-- /docker-entrypoint-initdb.d/.

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS vehicle_observations (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    speed_mps DOUBLE PRECISION NOT NULL
        CHECK (speed_mps >= 0),
    location GEOMETRY(Point, 4326) NOT NULL
);

-- Meter-based proximity queries (ST_DWithin on geography).
CREATE INDEX IF NOT EXISTS
    idx_vehicle_observations_location_geog
ON vehicle_observations
USING GIST ((location::geography));

-- Per-vehicle lookups (WHERE vehicle_id = ?). A plain single-column
-- B-tree: a (vehicle_id, id) composite was measured and gave the same
-- plan while being about four times larger.
CREATE INDEX IF NOT EXISTS
    idx_vehicle_observations_vehicle_id
ON vehicle_observations (vehicle_id);


CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS vehicle_observations (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    speed_mps DOUBLE PRECISION NOT NULL
        CHECK (speed_mps >= 0),
    location GEOMETRY(Point, 4326) NOT NULL
);

CREATE INDEX IF NOT EXISTS
    idx_vehicle_observations_location_geog
ON vehicle_observations
USING GIST ((location::geography));

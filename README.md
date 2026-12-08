# Autonomy Map API

[![CI](https://github.com/nathanpasley61/autonomy-map-api/actions/workflows/ci.yml/badge.svg)](https://github.com/nathanpasley61/autonomy-map-api/actions/workflows/ci.yml)

A small, containerized geospatial backend: vehicles report position and speed
observations, and clients can query them by vehicle or by distance in meters.
A minimal in-memory routing endpoint sits alongside it.

This is an independent portfolio project. It is scoped as a backend
fundamentals exercise (spatial database design, API validation, failure
handling, reproducible environments, tests), not a production fleet system.
See [Current limitations](#current-limitations) for what it deliberately
does not do.

## Objectives

- Store vehicle observations with real spatial types (PostGIS), not loose
  latitude/longitude columns.
- Answer proximity questions in **meters**, backed by a spatial index.
- Validate input at the API boundary and keep the database's own constraints
  as a second line of defense.
- Distinguish *the database is down* (503) from *a query is wrong* (500)
  without leaking internals to clients.
- Be reproducible: one command to run it, one command to test it, CI on every
  push.

## Architecture

```mermaid
flowchart LR
    client["HTTP client"] -->|JSON over HTTP| main

    subgraph compose["Docker Compose"]
        subgraph api["api container: FastAPI + Uvicorn"]
            main["main.py<br/>endpoints, error handlers"]
            models["models.py<br/>Pydantic validation"]
            routing["routing.py<br/>BFS over in-memory graph"]
            database["database.py<br/>psycopg 3 data access"]
            config["config.py<br/>validated environment config"]
            main --> models
            main --> routing
            main --> database
            database --> config
        end
        db[("db container<br/>PostgreSQL 17 + PostGIS 3.7")]
        database -->|SQL| db
    end
```

Request flow for `POST /observations`: Pydantic validates the body, then
`database.insert_observation` opens a short-lived connection and runs one
parameterized `INSERT` inside a transaction that commits on success and rolls
back on any exception.

## Technology stack

| Layer | Choice |
| --- | --- |
| Language | Python 3.12 |
| API | FastAPI, Uvicorn, Pydantic v2 |
| Database | PostgreSQL 17 + PostGIS 3.7 (`postgis/postgis:17-3.7`) |
| Driver | psycopg 3 (parameterized queries only) |
| Packaging | Docker (non-root user), Docker Compose |
| Tests | pytest, pytest-cov, httpx / FastAPI `TestClient` |
| CI | GitHub Actions with a PostGIS service container |

## Database schema

Defined in [`init.sql`](init.sql). The script is idempotent (`IF NOT EXISTS`
throughout) and never drops or alters data.

`vehicle_observations`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `BIGINT GENERATED ALWAYS AS IDENTITY` | Primary key |
| `vehicle_id` | `TEXT NOT NULL` | Caller-supplied identifier |
| `observed_at` | `TIMESTAMPTZ NOT NULL DEFAULT NOW()` | Set by the server at insert time |
| `speed_mps` | `DOUBLE PRECISION NOT NULL CHECK (speed_mps >= 0)` | Meters per second |
| `location` | `GEOMETRY(Point, 4326) NOT NULL` | WGS 84, stored as (longitude, latitude) |

Indexes

| Index | Definition | Serves |
| --- | --- | --- |
| `vehicle_observations_pkey` | B-tree on `id` | Primary key |
| `idx_vehicle_observations_vehicle_id` | B-tree on `(vehicle_id)` | `GET /observations/{vehicle_id}` |
| `idx_vehicle_observations_location_geog` | GiST on `((location::geography))` | `GET /observations/nearby` |

## API endpoints

Interactive documentation is served at `http://localhost:8000/docs`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness. Does not touch the database. |
| GET | `/health/ready` | Readiness. 200 if the database is reachable, else 503. |
| GET | `/route?start=A&destination=D` | Fewest-segments route over a small in-memory graph. |
| POST | `/observations` | Store an observation. |
| GET | `/observations/{vehicle_id}` | Speeds recorded for one vehicle, oldest first. |
| GET | `/observations/nearby` | Observations within a radius, nearest first. |

Validation rules: `latitude` in [-90, 90], `longitude` in [-180, 180],
`speed_mps >= 0`, and all three must be finite numbers. `vehicle_id` is
trimmed and must be 1-64 characters. For `/observations/nearby`, `radius_m`
is in (0, 100000] and `limit` is 1-1000 (default 100).

Example requests and responses (captured from a local run):

```bash
curl http://localhost:8000/health/ready
# {"status":"ready","service":"autonomy-map-api"}

curl "http://localhost:8000/route?start=A&destination=D"
# {"start":"A","destination":"D","path":["A","B","D"]}

curl -X POST http://localhost:8000/observations \
  -H 'Content-Type: application/json' \
  -d '{"vehicle_id":"AV-001","latitude":30.2672,"longitude":-97.7431,"speed_mps":12.5}'
# {"message":"Observation stored","id":1,"observation":{"vehicle_id":"AV-001","latitude":30.2672,"longitude":-97.7431,"speed_mps":12.5}}

curl http://localhost:8000/observations/AV-001
# {"vehicle_id":"AV-001","count":2,"observations":[{"vehicle_id":"AV-001","speed_mps":12.5},{"vehicle_id":"AV-001","speed_mps":13.1}]}

curl "http://localhost:8000/observations/nearby?latitude=30.2672&longitude=-97.7431&radius_m=500&limit=2"
# {"count":2,"limit":2,"truncated":true,"observations":[
#   {"id":1,"vehicle_id":"AV-001","speed_mps":12.5,"latitude":30.2672,"longitude":-97.7431,"distance_m":0.0},
#   {"id":3,"vehicle_id":"AV-002","speed_mps":8.0,"latitude":30.269,"longitude":-97.744,"distance_m":217.52553644}]}
```

Error responses never include SQL, hostnames, or credentials:

```bash
# Invalid input -> 422 (location and reason only)
# {"detail":[{"loc":["body","latitude"],"msg":"Input should be less than or equal to 90","type":"less_than_equal"}]}

# Database unreachable -> 503
# {"detail":"Database temporarily unavailable"}

# Database reachable but the statement failed -> 500
# {"detail":"Internal server error"}
```

## Quick start

Requires Docker with Compose v2.

```bash
git clone https://github.com/nathanpasley61/autonomy-map-api.git
cd autonomy-map-api

cp .env.example .env          # then set POSTGRES_PASSWORD in .env
docker compose up --build -d

curl http://localhost:8000/health/ready
```

Then open <http://localhost:8000/docs>. Both published ports are bound to
`127.0.0.1` only. The database volume (`autonomy_pgdata`) is created
automatically on first run and persists across restarts.

Stop with `docker compose down`. Add `-v` only if you intend to delete the
database volume.

**Upgrading an existing local database.** `init.sql` runs automatically only
when the volume is empty. To apply a newer index to an existing volume, re-run
the (idempotent, non-destructive) script:

```bash
docker compose exec -T db psql -U autonomy -d autonomy_db < init.sql
```

### Configuration

| Variable | Required | Description |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | yes (compose) | Database password. Compose refuses to start without it. |
| `DATABASE_URL` | yes (API) | Set by compose for the container. Needed only to run the API or tests on the host. |
| `DB_CONNECT_TIMEOUT_SECONDS` | no | 1-60, default 5. |

The API validates configuration at startup and exits with a clear message
if `DATABASE_URL` is missing or malformed. Error messages never echo values.

## Automated testing

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

# the compose database must be running (it publishes 127.0.0.1:5432)
export DATABASE_URL=postgresql://autonomy:<your-password>@127.0.0.1:5432/autonomy_db
python -m pytest
```

**Isolation.** Tests never use the application database. A session fixture
creates a dedicated `autonomy_test` database on the same server, applies
`init.sql`, and drops it afterwards. Per-test cleanup truncates only that
database, guarded by a `current_database()` check. The fixture refuses to drop
an existing `autonomy_test` database that it did not create, and
`DATABASE_URL` is removed from the environment for every test that does not
request the database fixture, so an unintended database call fails loudly
instead of reaching a real database.

**What is covered** (130 tests):

- Proximity: points inside and outside a radius, a half-meter boundary check
  using PostGIS-measured distances, meters-vs-degrees behavior (same degree
  offset at 0 degrees and 60 degrees latitude), and a search across the
  antimeridian.
- Validation: coordinate and speed bounds, NaN/Infinity, missing and wrong-typed
  fields, blank and overlong vehicle IDs, maximum and excessive radius, valid
  and invalid result limits.
- Ordering and limits: nearest-first ordering, a `truncated` flag, and
  deterministic tie-breaking (the tie tests reorder rows on disk first, because
  otherwise tied rows happen to come back in insertion order and a missing
  tie-breaker would go unnoticed).
- Failure handling: unreachable database returns 503 with no leaked details;
  a reachable database with a missing table returns a generic 500; liveness
  stays up when the database is down; missing or invalid configuration.
- Transactions: a failed insert (database `CHECK` violation) leaves no row; a
  committed insert is visible from a separate connection.
- Schema: expected indexes exist, `init.sql` is safe to re-run without data
  loss, and each index is usable by its query.
- Routing: fewest-segments preference, cycles, ties, unreachable and unknown
  nodes.

Line coverage of the application modules was 100% on the last local run. That
number shows the code was exercised, not that every behavior is asserted. As a
check on the assertions, several deliberate bugs (swapped latitude/longitude,
a missing tie-breaker, planar degrees instead of meters, an off-by-one in
truncation, misclassifying an outage as a 500, a BFS without a visited check)
were each confirmed to make the suite fail.

The suite was developed against PostgreSQL 16 / PostGIS 3.4. Docker Compose
and CI use `postgis/postgis:17-3.7`.

## Engineering decisions and tradeoffs

**Geometry storage, geography queries.** `location` is stored as
`GEOMETRY(Point, 4326)` and queried through a `::geography` cast, so
`ST_DWithin` and `ST_Distance` work in meters on the WGS 84 spheroid. The GiST
index is built on the same `(location::geography)` expression, which is what
lets the planner use it. The tradeoff is that the query's expression must
match the index's exactly. A native `GEOGRAPHY` column would remove that
coupling at the cost of fewer available functions.

**Deterministic results.** Proximity results are ordered by distance, then by
`id`, so identical locations come back in a stable order and `limit` is
reproducible. The query fetches `limit + 1` rows to report `truncated` without
a second `COUNT(*)` query.

**Two error classes, two status codes.** `database.py` translates psycopg
errors into `DatabaseUnavailableError` (connection or operational failures,
HTTP 503) and `DatabaseQueryError` (bad SQL, constraint violations, missing
tables, HTTP 500). An outage is something a client or load balancer should
retry. A broken query is a bug. Details are logged server-side only.

**Validation at the boundary, constraints at the data layer.** Pydantic
rejects bad input with a 422. The database `CHECK (speed_mps >= 0)` remains as
a second line of defense and is tested directly. FastAPI's default 422 handler
echoes the rejected input, which crashes on NaN/Infinity, so a custom handler
returns only the location and reason of each problem.

**A connection per call, no pool.** Each data-access function opens a
short-lived connection inside a transaction that commits or rolls back as a
unit. This is the simplest correct design at this scale. A pool would be the
next step under real concurrency.

**BFS with parent pointers.** The router records each node's parent the first
time it is discovered and rebuilds the path at the end. That avoids copying a
path list per queue entry and prevents revisiting nodes on cyclic graphs.
Complexity is O(V + E). It minimizes the number of road segments, not distance
or travel time, because edges are unweighted.

**Tests use a real PostGIS server, not mocks.** The behaviors that matter here
(index use, meter-based distance, constraint violations, transaction rollback)
exist only in the database, so mocking it would test very little.

**Reproducibility.** Direct dependencies are pinned (transitive ones are not),
and Python 3.12 is used in the Dockerfile, CI, and docs. The image runs as a
non-root user and contains only runtime code. Compose requires
`POSTGRES_PASSWORD` and binds ports to localhost. `.env` is git-ignored;
`.env.example` holds placeholders.

## Spatial indexing and meter-based proximity queries

```sql
SELECT id, vehicle_id, speed_mps, ST_Y(location), ST_X(location),
       ST_Distance(location::geography, :point::geography) AS distance_m
FROM vehicle_observations
WHERE ST_DWithin(location::geography, :point::geography, :radius_m)
ORDER BY distance_m, id
LIMIT :limit_plus_one;
```

`ST_DWithin` on `geography` takes its radius in meters, so a 500 m search means
500 m everywhere on the globe. A planar query on degrees cannot do that: 0.001
degrees of longitude spans roughly 111 m at the equator but roughly 56 m at 60
degrees north. A test asserts exactly this, and another confirms that a search
at longitude -179.9999 finds a point at +179.9999.

## Query plan findings

Measured on a deterministic synthetic dataset: 200,000 rows, 5,000 vehicle IDs
(about 40 observations each), uniformly random points in a 0.5 x 0.5 degree box
near Austin. PostgreSQL 16 / PostGIS 3.4, plain `EXPLAIN` (no timing). Costs
are the planner's relative estimates, not measured durations, and I have not
benchmarked latency or throughput.

**Vehicle lookup**, `WHERE vehicle_id = 'V1234' ORDER BY id`

| | Plan | Estimated cost |
| --- | --- | --- |
| Before (no `vehicle_id` index) | Parallel Seq Scan, Sort, Gather Merge | 4744.15 .. 4746.91 |
| After (`idx_vehicle_observations_vehicle_id`) | Bitmap Index Scan, Bitmap Heap Scan, Sort | 150.25 .. 150.35 |

The sequential scan is replaced by an index lookup. The 30 matching rows are
still sorted, which is cheap at this size.

**Proximity query**, 500 m radius, `LIMIT 101`: the plan uses
`idx_vehicle_observations_location_geog` for a bounding-box pre-filter
(`&&` against an expanded search area) and then applies the exact `ST_DWithin`
test as a filter, followed by a sort on distance. Estimated cost 1371.33 ..
1371.38. The planner estimated 20 rows and the query returned 54, a reminder
that these estimates are rough for spatial predicates.

**A composite index was measured and rejected.** I first tried
`(vehicle_id, id)` hoping to serve `ORDER BY id` straight from the index. For
both a typical vehicle (about 40 rows) and a heavy one (5,000 rows) the planner
chose the same bitmap scan plus sort as with a plain `(vehicle_id)` index, and
the composite was about four times larger (6.3 MB vs 1.4 MB). The plain index
is what the schema uses.

Index sizes on this dataset: GiST 13 MB, `vehicle_id` B-tree 1.4 MB, primary
key 4.4 MB.

## Current limitations

- **The routing graph is a four-node toy**, hard-coded in `routing.py`, and
  routing is unconnected to the stored observations. This is not map matching,
  path planning, or any autonomy capability.
- Routing minimizes segment count only (no distances, speeds, or one-way
  weights).
- No authentication, TLS, or rate limiting.
- No connection pooling; a new connection is opened per call.
- No migration tool. `init.sql` runs automatically only on an empty volume;
  later changes must be applied by re-running the idempotent script.
- `GET /observations/{vehicle_id}` is unbounded and returns only `vehicle_id`
  and `speed_mps` (no timestamp or location).
- The literal vehicle ID `nearby` cannot be read through
  `/observations/{vehicle_id}`, because `/observations/nearby` takes
  precedence.
- `limit` caps proximity results but there is no cursor or pagination.
- `observed_at` is the server's insert time, not a vehicle-reported timestamp.
- No data retention, partitioning, or bulk ingestion path.
- The test suite needs a database role that can create databases and the
  PostGIS extension (the compose `autonomy` role can).
- Performance has not been benchmarked; plan findings above are estimates on
  synthetic data.

## Future development

- Load a real road network (for example an OpenStreetMap extract), and route
  with weighted Dijkstra or A* using distance or travel time.
- Snap observations to road segments (map matching) and expose nearest-segment
  queries.
- Use PostGIS k-nearest-neighbor ordering (`<->`) for nearest-N queries.
- Add pagination for list endpoints and bounds for the per-vehicle query.
- Add a connection pool and basic request metrics/structured logging.
- Adopt a migration tool once the schema starts changing regularly.
- Accept vehicle-reported timestamps and batch ingestion.

## Project layout

```
main.py                 FastAPI app, endpoints, error handlers
models.py               Request model and validation rules
routing.py              BFS route finding
database.py             Data access and error translation
config.py               Environment configuration and validation
init.sql                Schema and indexes (idempotent)
compose.yaml            api + PostGIS services
Dockerfile              Runtime image (Python 3.12, non-root)
requirements.txt        Pinned runtime dependencies
requirements-dev.txt    Pinned test dependencies
.env.example            Placeholder configuration
pytest.ini
tests/                  Test suite and fixtures
.github/workflows/ci.yml
```

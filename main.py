import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from config import ConfigurationError, get_connect_timeout, get_database_url
from database import (
    DatabaseQueryError,
    DatabaseUnavailableError,
    check_connection,
    get_nearby_observations,
    get_vehicle_observations,
    insert_observation,
)
from models import VehicleObservation
from routing import find_route, roads

logger = logging.getLogger(__name__)

MAX_RADIUS_M = 100_000
DEFAULT_LIMIT = 100
MAX_LIMIT = 1000


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fail fast at startup, with a clear message, if configuration is bad.
    get_database_url()
    get_connect_timeout()
    yield


app = FastAPI(title="Autonomy Map API", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, error: RequestValidationError
):
    """Return 422 with the location and reason of each problem.

    FastAPI's default handler echoes the rejected input back. For values
    such as NaN or Infinity that is not valid JSON and crashes the
    response, so the input is deliberately left out.
    """
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {
                    "loc": list(item["loc"]),
                    "msg": item["msg"],
                    "type": item["type"],
                }
                for item in error.errors()
            ]
        },
    )


@app.exception_handler(DatabaseUnavailableError)
async def database_unavailable_handler(
    request: Request, error: DatabaseUnavailableError
):
    return JSONResponse(
        status_code=503,
        content={"detail": "Database temporarily unavailable"},
    )


@app.exception_handler(DatabaseQueryError)
async def database_query_error_handler(
    request: Request, error: DatabaseQueryError
):
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


@app.exception_handler(ConfigurationError)
async def configuration_error_handler(
    request: Request, error: ConfigurationError
):
    logger.error("Configuration error: %s", error)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


@app.get("/health")
def health_check():
    """Liveness: the process is up. Does not touch the database."""
    return {"status": "ok", "service": "autonomy-map-api"}


@app.get("/health/ready")
def readiness_check():
    """Readiness: the database is reachable (503 otherwise)."""
    check_connection()
    return {"status": "ready", "service": "autonomy-map-api"}


@app.get("/route")
def get_route(start: str, destination: str):
    try:
        path = find_route(roads, start, destination)
    except ValueError as error:
        raise HTTPException(
            status_code=400, detail=str(error)
        ) from error

    if path is None:
        raise HTTPException(status_code=404, detail="No route found")

    return {"start": start, "destination": destination, "path": path}


# Declared before /observations/{vehicle_id}: routes match in order, and
# the literal "nearby" segment must not be captured as a vehicle_id.
@app.get("/observations/nearby")
def nearby_observations(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_m: float = Query(gt=0, le=MAX_RADIUS_M),
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
):
    observations, truncated = get_nearby_observations(
        latitude, longitude, radius_m, limit
    )

    return {
        "count": len(observations),
        "limit": limit,
        "truncated": truncated,
        "observations": observations,
    }


@app.get("/observations/{vehicle_id}")
def read_vehicle_observations(
    vehicle_id: str = Path(min_length=1, max_length=64, pattern=r"\S"),
):
    # Same normalization as VehicleObservation.vehicle_id on write.
    vehicle_id = vehicle_id.strip()
    rows = get_vehicle_observations(vehicle_id)

    return {
        "vehicle_id": vehicle_id,
        "count": len(rows),
        "observations": [
            {"vehicle_id": row[0], "speed_mps": row[1]} for row in rows
        ],
    }


@app.post("/observations", status_code=201)
def create_observation(observation: VehicleObservation):
    observation_id = insert_observation(observation)

    return {
        "message": "Observation stored",
        "id": observation_id,
        "observation": observation.model_dump(),
    }

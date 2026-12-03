
from fastapi import FastAPI, HTTPException
from routing import find_route, roads
from models import VehicleObservation
from database import get_vehicle_observations
from database import insert_observation
from fastapi import FastAPI, HTTPException, Query
from database import get_nearby_observations


app = FastAPI(title="Autonomy Map API")


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "autonomy-map-api"}
    

@app.get("/route")
def get_route(start: str, destination: str):
    try:
        path = find_route(roads, start, destination)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error

    if path is None:
        raise HTTPException(
            status_code=404,
            detail="No route found"
        )

    return {
        "start": start,
        "destination": destination,
        "path": path
    }


@app.get("/observations/nearby")
def nearby_observations(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_m: float = Query(gt=0, le=100000)
):
    observations = get_nearby_observations(
        latitude, longitude, radius_m
    )

    return {
        "count": len(observations),
        "observations": observations
    }


@app.get("/observations/{vehicle_id}")
def read_vehicle_observations(vehicle_id: str):
    rows = get_vehicle_observations(vehicle_id)

    return {
        "vehicle_id": vehicle_id,
        "count": len(rows),
        "observations": [
            {
                "vehicle_id": row[0],
                "speed_mps": row[1]
            }
            for row in rows
        ]
    }


@app.post("/observations", status_code=201)
def create_observation(observation: VehicleObservation):
    ob_id = insert_observation(observation)

    return {
        "message": "Observation stored",
        "id": ob_id,
        "observation": observation.model_dump()
    }
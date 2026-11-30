
from fastapi import FastAPI, HTTPException
from routing import find_route, roads
from models import VehicleObservation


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

@app.post("/observations")
def create_observation(observation: VehicleObservation):
    return {
        "message": "Observation accepted",
        "observation": observation.model_dump()
    }

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

# Surrounding whitespace is stripped before validation, so "   " is
# rejected the same way as "".
VehicleId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64),
]


class VehicleObservation(BaseModel):
    vehicle_id: VehicleId
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    speed_mps: float = Field(ge=0, allow_inf_nan=False)

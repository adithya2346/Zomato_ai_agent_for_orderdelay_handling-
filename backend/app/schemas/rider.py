from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RiderStatus = Literal["available", "assigned", "in_transit", "offline"]
VehicleType = Literal["bike", "scooter", "ev_bike", "bicycle"]


class RiderBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    phone: str = Field(..., min_length=5, max_length=20)
    vehicle_type: VehicleType = "bike"
    status: RiderStatus = "available"
    current_lat: float
    current_lng: float
    avg_speed_kmh: float = Field(default=24.0, gt=0)
    active_deliveries: int = Field(default=0, ge=0)


class RiderCreate(RiderBase):
    pass


class RiderRead(RiderBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RestaurantBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    cuisine_type: str = Field(..., min_length=1, max_length=80)
    city_zone: str = Field(..., min_length=1, max_length=80)
    avg_prep_time_mins: float = Field(default=18.0, gt=0)
    current_kitchen_load: float = Field(default=0.35, ge=0.0, le=1.0)
    active_orders_count: int = Field(default=0, ge=0)
    rating: float = Field(default=4.2, ge=0.0, le=5.0)


class RestaurantCreate(RestaurantBase):
    pass


class RestaurantRead(RestaurantBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime

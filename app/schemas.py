"""
Pydantic request/response models — these are the source of truth used to
generate openapi.yaml's schemas (kept in sync manually for this exercise).
"""
from datetime import date

from pydantic import BaseModel, Field, model_validator


class WeatherFetchRequest(BaseModel):
    venue_id: int = Field(..., gt=0, description="Existing venue.id to fetch weather for")
    start_date: date = Field(..., description="Inclusive start date, YYYY-MM-DD")
    end_date: date = Field(..., description="Inclusive end date, YYYY-MM-DD")

    @model_validator(mode="after")
    def check_date_order(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class WeatherFetchResponse(BaseModel):
    status: str = "success"
    venue_id: int
    venue_name: str
    start_date: date
    end_date: date
    hours_fetched: int
    rows_inserted: int
    rows_updated: int


class ErrorResponse(BaseModel):
    status: str = "error"
    error_code: str
    message: str

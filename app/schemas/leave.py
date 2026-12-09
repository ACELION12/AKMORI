
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


LeaveType = Literal["annual", "sick", "unpaid"]


class LeaveRequestCreate(BaseModel):
    workflow_id: int = Field(gt=0)
    leave_type: LeaveType
    start_date: date
    end_date: date
    reason: str | None = Field(default=None, max_length=2000)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value):
        if value is not None:
            value = value.strip()
            return value or None
        return value

    @model_validator(mode="after")
    def validate_date_range(self):
        if self.end_date < self.start_date:
            raise ValueError("End date cannot be earlier than start date.")
        return self


class LeaveRequestResponse(BaseModel):
    id: int
    approval_request_id: int
    approval_status: str
    leave_type: str
    start_date: date
    end_date: date
    reason: str | None
    created_at: object

    model_config = {"from_attributes": True}

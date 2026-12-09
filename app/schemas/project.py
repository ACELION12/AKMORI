
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class ProjectCreate(BaseModel):

    name: str = Field(min_length=2, max_length=150)

    description: str | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:

        value = value.strip()

        if len(value) < 2:
            raise ValueError(
                "Project name must contain at least 2 characters."
            )

        return value


class ProjectResponse(BaseModel):

    id: int

    organization_id: int

    name: str

    description: str | None

    status: str

    created_by: int

    created_at: datetime

    updated_at: datetime

    model_config = {"from_attributes": True}

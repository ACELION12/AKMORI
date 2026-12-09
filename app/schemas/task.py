
from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    Field,
    field_validator,
    model_validator,
)


TaskStatus = Literal[
    "todo",
    "in_progress",
    "in_review",
    "completed",
    "cancelled",
]

TaskPriority = Literal[
    "low",
    "medium",
    "high",
    "urgent",
]


class TaskCreate(BaseModel):

    title: str = Field(min_length=2, max_length=200)

    description: str | None = None

    assigned_to: int | None = None

    priority: TaskPriority = "medium"

    due_at: datetime | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:

        value = value.strip()

        if len(value) < 2:
            raise ValueError(
                "Task title must contain at least 2 characters."
            )

        return value


class TaskUpdate(BaseModel):

    title: str | None = Field(
        default=None,
        min_length=2,
        max_length=200,
    )

    description: str | None = None

    assigned_to: int | None = None

    status: TaskStatus | None = None

    priority: TaskPriority | None = None

    due_at: datetime | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_null_title(cls, data):

        if (
            isinstance(data, dict)
            and "title" in data
            and data["title"] is None
        ):
            raise ValueError("Task title cannot be null.")

        return data

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:

        if value is None:
            return None

        value = value.strip()

        if len(value) < 2:
            raise ValueError(
                "Task title must contain at least 2 characters."
            )

        return value


class TaskResponse(BaseModel):

    id: int

    project_id: int

    title: str

    description: str | None

    assigned_to: int | None

    created_by: int

    status: TaskStatus

    priority: TaskPriority

    due_at: datetime | None

    created_at: datetime

    updated_at: datetime

    model_config = {"from_attributes": True}


from datetime import datetime

from typing import Literal

from pydantic import BaseModel, Field


NotificationEventType = Literal[
    "approval_submitted",
    "approval_required",
    "approval_approved",
    "approval_rejected",
    "task_created",
]

NotificationResourceType = Literal[
    "approval_request",
    "task",
    "leave_request",
]


class NotificationResponse(BaseModel):
    id: int
    organization_id: int
    recipient_id: int
    actor_id: int | None
    event_type: NotificationEventType
    title: str
    message: str
    resource_type: NotificationResourceType
    resource_id: int | None
    is_read: bool
    created_at: datetime
    read_at: datetime | None

    model_config = {"from_attributes": True}


class NotificationReadResponse(BaseModel):
    id: int
    is_read: bool
    read_at: datetime

    model_config = {"from_attributes": True}


class NotificationUnreadCountResponse(BaseModel):
    unread_count: int = Field(ge=0)


class NotificationMarkAllReadResponse(BaseModel):
    updated_count: int = Field(ge=0)

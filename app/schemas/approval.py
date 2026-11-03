
from datetime import datetime
from typing import Literal
from pydantic import (
    BaseModel,
    Field,
    field_validator,
    model_validator,
)


class ApprovalWorkflowStepCreate(BaseModel):
    approver_user_id: int = Field(gt=0)
    name: str = Field(min_length=2, max_length=150)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()

        if len(value) < 2:
            raise ValueError(
                "Approval step name must contain at least 2 characters."
            )

        return value


class ApprovalWorkflowCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    description: str | None = None
    steps: list[ApprovalWorkflowStepCreate] = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()

        if len(value) < 2:
            raise ValueError(
                "Workflow name must contain at least 2 characters."
            )

        return value


class ApprovalWorkflowUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = None
    steps: list[ApprovalWorkflowStepCreate] | None = Field(
        default=None,
        min_length=1,
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None

        value = value.strip()

        if len(value) < 2:
            raise ValueError(
                "Workflow name must contain at least 2 characters."
            )

        return value

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError(
                "At least one workflow field must be provided."
            )

        return self


class ApprovalWorkflowStepResponse(BaseModel):
    id: int
    workflow_id: int
    version: int
    step_order: int
    approver_user_id: int
    name: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ApprovalWorkflowResponse(BaseModel):
    id: int
    organization_id: int
    name: str
    description: str | None
    current_version: int
    is_active: bool
    created_by: int
    created_at: datetime
    updated_at: datetime
    steps: list[ApprovalWorkflowStepResponse] = []

    model_config = {"from_attributes": True}

class ApprovalRequestCreate(BaseModel):
    workflow_id: int = Field(gt=0)
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()

        if len(value) < 2:
            raise ValueError(
                "Approval request title must contain at least 2 characters."
            )

        return value


class ApprovalDecisionCreate(BaseModel):
    decision: Literal["approve", "reject"]
    comments: str | None = Field(default=None, max_length=2000)

    # Explicit confirmation by the authenticated approver.
    signature_attestation: Literal[True]

class ApprovalActionResponse(BaseModel):
    id: int
    request_id: int
    step_order: int
    approver_user_id: int
    decision: str
    comments: str | None
    signature_attestation: bool
    decided_at: datetime

    model_config = {"from_attributes": True}


class ApprovalRequestResponse(BaseModel):
    id: int
    organization_id: int
    workflow_id: int
    workflow_version: int
    requester_id: int
    title: str
    description: str | None
    status: str
    current_step: int
    submitted_at: datetime
    completed_at: datetime | None
    actions: list[ApprovalActionResponse] = []

    model_config = {"from_attributes": True}

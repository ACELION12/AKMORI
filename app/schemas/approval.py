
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


class ApprovalTaskConfig(BaseModel):
    auto_create_task: bool = False
    project_id: int | None = Field(default=None, gt=0)
    assigned_to: int | None = Field(default=None, gt=0)
    priority: Literal["low", "medium", "high", "urgent"] = "medium"
    due_days: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_task_config(self):
        if self.auto_create_task:
            if self.project_id is None:
                raise ValueError(
                    "A project is required when automatic task creation is enabled."
                )

            if self.assigned_to is None:
                raise ValueError(
                    "A task assignee is required when automatic task creation is enabled."
                )

        elif (
            self.project_id is not None
            or self.assigned_to is not None
            or self.due_days is not None
        ):
            raise ValueError(
                "Task settings cannot be provided when automatic task creation is disabled."
            )

        return self


class ApprovalWorkflowCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    description: str | None = None
    steps: list[ApprovalWorkflowStepCreate] = Field(min_length=1)

    task_config: ApprovalTaskConfig = Field(
        default_factory=ApprovalTaskConfig
    )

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

    task_config: ApprovalTaskConfig | None = None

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

    steps: list[ApprovalWorkflowStepResponse] = Field(
        default_factory=list
    )

    task_config: ApprovalTaskConfig = Field(
        default_factory=ApprovalTaskConfig
    )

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

    resulting_task_id: int | None = None

    actions: list[ApprovalActionResponse] = Field(
        default_factory=list
    )

    model_config = {"from_attributes": True}

class DecisionPassportPersonResponse(BaseModel):
    id: int
    full_name: str
    email: str


class DecisionPassportStepResponse(BaseModel):
    step_order: int
    name: str
    approver_user_id: int
    approver_name: str


class DecisionPassportDecisionResponse(BaseModel):
    id: int
    step_order: int
    approver_user_id: int
    approver_name: str
    decision: str
    comments: str | None
    signature_attestation: bool
    decided_at: datetime


class DecisionPassportTaskResponse(BaseModel):
    id: int
    project_id: int
    project_name: str
    title: str
    description: str | None
    assigned_to: int | None
    assignee_name: str | None
    created_by: int
    status: str
    priority: str
    due_at: datetime | None
    created_at: datetime


class DecisionPassportResponse(BaseModel):
    request_id: int
    organization_id: int

    title: str
    description: str | None
    status: str
    current_step: int

    submitted_at: datetime
    completed_at: datetime | None

    requester: DecisionPassportPersonResponse

    workflow_id: int
    workflow_name: str
    workflow_version: int

    workflow_steps: list[DecisionPassportStepResponse]
    decisions: list[DecisionPassportDecisionResponse]

    task_config: ApprovalTaskConfig

    resulting_task: DecisionPassportTaskResponse | None

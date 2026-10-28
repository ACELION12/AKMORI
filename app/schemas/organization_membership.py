from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


OrganizationRole = Literal["owner", "admin", "member"]


class OrganizationMemberCreate(BaseModel):
    email: str = Field(min_length=3, max_length=255)


class OrganizationMemberResponse(BaseModel):
    user_id: int
    full_name: str
    email: str
    role: OrganizationRole
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrganizationMemberRoleUpdate(BaseModel):
    role: Literal["admin", "member"]
    
class OrganizationOwnershipTransfer(BaseModel):
    new_owner_user_id: int = Field(gt=0)

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.dependencies import get_db
from app.models.user import User
from app.schemas.organization import OrganizationCreate, OrganizationResponse
from app.schemas.organization_membership import (
    OrganizationMemberCreate,
    OrganizationMemberResponse,
    OrganizationMemberRoleUpdate,
    OrganizationOwnershipTransfer,
)
from app.services.organization_membership_service import (
    add_organization_member,
    list_organization_members,
    require_organization_membership,
    require_organization_roles,
    transfer_organization_ownership,
    update_organization_member_role,
)
from app.services.organization_service import (
    create_organization,
    list_organizations,
)

router = APIRouter(
    prefix="/organizations",
    tags=["Organizations"],
    dependencies=[Depends(get_current_user)],
)



@router.post(
    "/",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_organization_endpoint(
    organization_data: OrganizationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return create_organization(
            db,
            organization_data,
            owner_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create organization.",
        ) from exc



@router.get("/", response_model=list[OrganizationResponse])
def list_organizations_endpoint(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return list_organizations(
            db,
            user_id=current_user.id,
            skip=skip,
            limit=limit,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve organizations.",
        ) from exc

@router.get(
    "/{organization_id}/members",
    response_model=list[OrganizationMemberResponse],
)
def list_organization_members_endpoint(
    organization_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        require_organization_membership(
            db=db,
            organization_id=organization_id,
            user_id=current_user.id,
        )

        members = list_organization_members(
            db=db,
            organization_id=organization_id,
        )

        return [
            {
                "user_id": membership.user_id,
                "full_name": user.full_name,
                "email": user.email,
                "role": membership.role,
                "created_at": membership.created_at,
            }
            for membership, user in members
        ]

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve organization members.",
        ) from exc


@router.post(
    "/{organization_id}/members",
    response_model=OrganizationMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_organization_member_endpoint(
    organization_id: int,
    member_data: OrganizationMemberCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        membership, user = add_organization_member(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
            member_data=member_data,
        )

        return {
            "user_id": membership.user_id,
            "full_name": user.full_name,
            "email": user.email,
            "role": membership.role,
            "created_at": membership.created_at,
        }

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        message = str(exc)

        if message.startswith("No user found"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=message,
        ) from exc

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to add organization member.",
        ) from exc

@router.patch(
    "/{organization_id}/members/{user_id}/role",
    response_model=OrganizationMemberResponse,
)
def update_organization_member_role_endpoint(
    organization_id: int,
    user_id: int,
    role_data: OrganizationMemberRoleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        membership, user = update_organization_member_role(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
            target_user_id=user_id,
            role_data=role_data,
        )

        return {
            "user_id": membership.user_id,
            "full_name": user.full_name,
            "email": user.email,
            "role": membership.role,
            "created_at": membership.created_at,
        }

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        message = str(exc)

        if message in {
            "This user is not a member of the organization.",
            "User account not found.",
        }:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=message,
        ) from exc

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to update organization member role.",
        ) from exc


@router.post(
    "/{organization_id}/transfer-ownership",
    response_model=OrganizationMemberResponse,
)
def transfer_organization_ownership_endpoint(
    organization_id: int,
    transfer_data: OrganizationOwnershipTransfer,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        membership, user = transfer_organization_ownership(
            db=db,
            organization_id=organization_id,
            actor_user_id=current_user.id,
            transfer_data=transfer_data,
        )

        return {
            "user_id": membership.user_id,
            "full_name": user.full_name,
            "email": user.email,
            "role": membership.role,
            "created_at": membership.created_at,
        }

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        message = str(exc)

        if message == "User account not found.":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=message,
        ) from exc

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to transfer organization ownership.",
        ) from exc

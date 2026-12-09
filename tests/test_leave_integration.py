
import os
from datetime import date, timedelta
from uuid import uuid4
from unittest.mock import patch

from app.models import approval_request
import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.models.user import User
from app.models.organization import Organization
from app.models.organization_membership import OrganizationMembership
from app.models.approval_workflow import (
    ApprovalWorkflow,
    ApprovalWorkflowStep,
)
from app.models.approval_request import ApprovalRequest, ApprovalAction
from app.models.leave_request import LeaveRequest

from app.schemas.approval import (
    ApprovalWorkflowCreate,
    ApprovalWorkflowStepCreate,
)
from app.schemas.leave import LeaveRequestCreate

from app.services.approval_service import create_approval_workflow
from app.services.leave_service import (
    create_leave_request,
    get_leave_request,
)


load_dotenv()

TEST_DATABASE_URL = (
    f"postgresql+psycopg://"
    f"{os.getenv('DB_USER')}:{os.getenv('DB_PASSWORD')}"
    f"@{os.getenv('DB_HOST', 'localhost')}:"
    f"{os.getenv('DB_PORT', '1817')}/akmori_test_db"
)


@pytest.fixture
def db():
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)

    if engine.url.database != "akmori_test_db":
        pytest.fail("Tests must run against akmori_test_db.")

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    session = TestingSessionLocal()

    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def create_test_organization(db):
    unique_id = uuid4().hex[:8]

    users = [
        User(
            full_name=f"Leave Integration User {i} {unique_id}",
            email=f"leave_integration_{i}_{unique_id}@example.com",
            hashed_password="test-password-hash",
            is_active=True,
        )
        for i in range(4)
    ]

    db.add_all(users)
    db.flush()

    organization = Organization(
        name=f"Leave Integration Org {unique_id}",
        slug=f"leave-integration-org-{unique_id}",
        is_active=True,
    )

    db.add(organization)
    db.flush()

    memberships = [
        OrganizationMembership(
            organization_id=organization.id,
            user_id=users[0].id,
            role="owner",
        ),
        OrganizationMembership(
            organization_id=organization.id,
            user_id=users[1].id,
            role="member",
        ),
        OrganizationMembership(
            organization_id=organization.id,
            user_id=users[2].id,
            role="member",
        ),
        OrganizationMembership(
            organization_id=organization.id,
            user_id=users[3].id,
            role="member",
        ),
    ]

    db.add_all(memberships)
    db.commit()

    return organization, users


def create_test_workflow(db, organization, users):
    workflow_data = ApprovalWorkflowCreate(
        name="Leave Approval",
        description="Integration test leave workflow",
        steps=[
            ApprovalWorkflowStepCreate(
                approver_user_id=users[2].id,
                name="Manager Approval",
            )
        ],
    )

    return create_approval_workflow(
        db,
        organization.id,
        users[0].id,
        workflow_data,
    )


def cleanup_test_organization(db, organization_id, user_ids):
    workflow_ids = select(ApprovalWorkflow.id).where(
        ApprovalWorkflow.organization_id == organization_id
    )

    request_ids = select(ApprovalRequest.id).where(
        ApprovalRequest.organization_id == organization_id
    )

    db.query(LeaveRequest).filter(
        LeaveRequest.approval_request_id.in_(request_ids)
    ).delete(synchronize_session=False)

    db.query(ApprovalAction).filter(
        ApprovalAction.request_id.in_(request_ids)
    ).delete(synchronize_session=False)

    db.query(ApprovalRequest).filter(
        ApprovalRequest.organization_id == organization_id
    ).delete(synchronize_session=False)

    db.query(ApprovalWorkflowStep).filter(
        ApprovalWorkflowStep.workflow_id.in_(workflow_ids)
    ).delete(synchronize_session=False)

    db.query(ApprovalWorkflow).filter(
        ApprovalWorkflow.organization_id == organization_id
    ).delete(synchronize_session=False)

    db.query(OrganizationMembership).filter(
        OrganizationMembership.organization_id == organization_id
    ).delete(synchronize_session=False)

    db.query(Organization).filter(
        Organization.id == organization_id
    ).delete(synchronize_session=False)

    db.query(User).filter(
        User.id.in_(user_ids)
    ).delete(synchronize_session=False)

    db.commit()


def test_leave_request_creates_linked_approval_request(db):
    organization, users = create_test_organization(db)

    organization_id = organization.id
    user_ids = [user.id for user in users]

    requester = users[1]

    try:
        workflow = create_test_workflow(db, organization, users)

        leave_data = LeaveRequestCreate(
            workflow_id=workflow.id,
            leave_type="annual",
            start_date=date.today() + timedelta(days=5),
            end_date=date.today() + timedelta(days=7),
            reason="Family vacation",
        )

        leave_request = create_leave_request(
            db=db,
            organization_id=organization_id,
            actor_user_id=requester.id,
            leave_data=leave_data,
        )

        approval_request = db.get(
            ApprovalRequest,
            leave_request["approval_request_id"],
)

        assert leave_request["id"] is not None
        assert approval_request is not None
        assert (
            approval_request.id
            == leave_request["approval_request_id"]
)
        assert leave_request["approval_status"] == "pending"
        assert approval_request.organization_id == organization_id
        assert approval_request.workflow_id == workflow.id
        assert approval_request.workflow_version == 1
        assert approval_request.status == "pending"
        assert approval_request.current_step == 1

        assert approval_request.title == "Leave request: annual"
        assert leave_request["leave_type"] == "annual"
        assert leave_request["reason"] == "Family vacation"

    finally:
        cleanup_test_organization(
            db,
            organization_id,
            user_ids,
        )


def test_leave_request_rolls_back_approval_request_on_failure(db):
    organization, users = create_test_organization(db)

    organization_id = organization.id
    user_ids = [user.id for user in users]

    try:
        workflow = create_test_workflow(db, organization, users)

        leave_data = LeaveRequestCreate(
            workflow_id=workflow.id,
            leave_type="sick",
            start_date=date.today() + timedelta(days=2),
            end_date=date.today() + timedelta(days=3),
            reason="Medical leave",
        )

        with (
            patch(
                "app.services.leave_service.LeaveRequest",
                side_effect=RuntimeError("Simulated leave creation failure"),
            ),
            pytest.raises(
                RuntimeError,
                match="Simulated leave creation failure",
            ),
        ):
            create_leave_request(
                db=db,
                organization_id=organization_id,
                actor_user_id=users[1].id,
                leave_data=leave_data,
            )

        saved_approval_requests = db.scalars(
            select(ApprovalRequest).where(
                ApprovalRequest.organization_id == organization_id
            )
        ).all()

        saved_leave_requests = db.scalars(
            select(LeaveRequest)
            .join(
                ApprovalRequest,
                LeaveRequest.approval_request_id == ApprovalRequest.id,
            )
            .where(
                ApprovalRequest.organization_id == organization_id
            )
        ).all()

        assert saved_approval_requests == []
        assert saved_leave_requests == []

    finally:
        db.rollback()
        cleanup_test_organization(
            db,
            organization_id,
            user_ids,
        )


def test_user_cannot_access_another_organizations_leave_request(db):
    organization_a, users_a = create_test_organization(db)
    organization_b, users_b = create_test_organization(db)

    organization_a_id = organization_a.id
    organization_b_id = organization_b.id

    user_ids_a = [user.id for user in users_a]
    user_ids_b = [user.id for user in users_b]

    try:
        workflow = create_test_workflow(db, organization_a, users_a)

        leave_data = LeaveRequestCreate(
            workflow_id=workflow.id,
            leave_type="annual",
            start_date=date.today() + timedelta(days=10),
            end_date=date.today() + timedelta(days=12),
            reason="Personal leave",
        )

        leave_request = create_leave_request(
            db=db,
            organization_id=organization_a_id,
            actor_user_id=users_a[1].id,
            leave_data=leave_data,
        )

        with pytest.raises(
            LookupError,
            match="not found",
        ):
            get_leave_request(
                db=db,
                organization_id=organization_b_id,
                actor_user_id=users_b[1].id,
                leave_request_id=leave_request["id"],
            )

    finally:
        db.rollback()

        cleanup_test_organization(
            db,
            organization_a_id,
            user_ids_a,
        )

        cleanup_test_organization(
            db,
            organization_b_id,
            user_ids_b,
        )

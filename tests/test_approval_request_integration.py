
import os
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models.user import User
from app.models.organization import Organization
from app.models.organization_membership import OrganizationMembership
from app.models.approval_workflow import (
    ApprovalWorkflow,
    ApprovalWorkflowStep,
)
from app.models.approval_request import ApprovalRequest, ApprovalAction

from app.schemas.approval import (
    ApprovalWorkflowCreate,
    ApprovalWorkflowStepCreate,
    ApprovalWorkflowUpdate,
    ApprovalRequestCreate,
    ApprovalDecisionCreate,
)

from app.services.approval_service import (
    create_approval_workflow,
    update_approval_workflow,
    create_approval_request,
    decide_approval_request,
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
            full_name=f"Integration User {i} {unique_id}",
            email=f"integration_{i}_{unique_id}@example.com",
            hashed_password="test-password-hash",
            is_active=True,
        )
        for i in range(4)
    ]

    db.add_all(users)
    db.flush()

    organization = Organization(
        name=f"Integration Org {unique_id}",
        slug=f"integration-org-{unique_id}",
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


def cleanup_test_organization(db, organization_id, user_ids):
    workflow_ids = select(ApprovalWorkflow.id).where(
        ApprovalWorkflow.organization_id == organization_id
    )

    request_ids = select(ApprovalRequest.id).where(
        ApprovalRequest.organization_id == organization_id
    )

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


def test_sequential_approval_preserves_original_workflow_version(db):
    organization, users = create_test_organization(db)

    organization_id = organization.id
    user_ids = [user.id for user in users]

    requester = users[1]
    first_approver = users[2]
    second_approver = users[3]
    new_approver = users[0]

    try:
        workflow_data = ApprovalWorkflowCreate(
            name="Purchase Approval",
            description="Integration test workflow",
            steps=[
                ApprovalWorkflowStepCreate(
                    approver_user_id=first_approver.id,
                    name="Manager Approval",
                ),
                ApprovalWorkflowStepCreate(
                    approver_user_id=second_approver.id,
                    name="Finance Approval",
                ),
            ],
        )

        workflow = create_approval_workflow(
            db,
            organization_id,
            users[0].id,
            workflow_data,
        )

        assert workflow.current_version == 1

        request_data = ApprovalRequestCreate(
            workflow_id=workflow.id,
            title="Purchase Request",
            description="Request for equipment purchase",
        )

        approval_request = create_approval_request(
            db,
            organization_id,
            requester.id,
            request_data,
        )

        assert approval_request.workflow_version == 1
        assert approval_request.current_step == 1

        updated_workflow_data = ApprovalWorkflowUpdate(
            steps=[
                ApprovalWorkflowStepCreate(
                    approver_user_id=new_approver.id,
                    name="New Approval Step",
                )
            ]
        )

        updated_workflow = update_approval_workflow(
            db,
            organization_id,
            workflow.id,
            users[0].id,
            updated_workflow_data,
        )

        assert updated_workflow.current_version == 2

        first_decision = ApprovalDecisionCreate(
            decision="approve",
            comments="First approval completed",
            signature_attestation=True,
        )

        approval_request = decide_approval_request(
            db,
            organization_id,
            approval_request.id,
            first_approver.id,
            first_decision,
        )

        assert approval_request.status == "pending"
        assert approval_request.current_step == 2
        assert approval_request.workflow_version == 1

        second_decision = ApprovalDecisionCreate(
            decision="approve",
            comments="Final approval completed",
            signature_attestation=True,
        )

        approval_request = decide_approval_request(
            db,
            organization_id,
            approval_request.id,
            second_approver.id,
            second_decision,
        )

        assert approval_request.status == "approved"
        assert approval_request.workflow_version == 1
        assert approval_request.completed_at is not None

        actions = db.scalars(
            select(ApprovalAction)
            .where(ApprovalAction.request_id == approval_request.id)
            .order_by(ApprovalAction.step_order)
        ).all()

        assert len(actions) == 2
        assert actions[0].approver_user_id == first_approver.id
        assert actions[1].approver_user_id == second_approver.id

        assert all(action.decision == "approve" for action in actions)
        assert all(action.signature_attestation for action in actions)

        assert new_approver.id not in [
            action.approver_user_id for action in actions
        ]

    finally:
        cleanup_test_organization(db, organization_id, user_ids)


def test_database_prevents_duplicate_approval_actions(db):
    organization, users = create_test_organization(db)

    organization_id = organization.id
    user_ids = [user.id for user in users]

    requester = users[1]
    approver = users[2]

    try:
        workflow_data = ApprovalWorkflowCreate(
            name="Single Step Approval",
            description="Duplicate action integration test",
            steps=[
                ApprovalWorkflowStepCreate(
                    approver_user_id=approver.id,
                    name="Manager Approval",
                )
            ],
        )

        workflow = create_approval_workflow(
            db,
            organization_id,
            users[0].id,
            workflow_data,
        )

        request_data = ApprovalRequestCreate(
            workflow_id=workflow.id,
            title="Duplicate Action Test",
            description="Testing database uniqueness",
        )

        approval_request = create_approval_request(
            db,
            organization_id,
            requester.id,
            request_data,
        )

        first_action = ApprovalAction(
            request_id=approval_request.id,
            step_order=1,
            approver_user_id=approver.id,
            decision="approve",
            comments="First action",
            signature_attestation=True,
        )

        db.add(first_action)
        db.commit()

        duplicate_action = ApprovalAction(
            request_id=approval_request.id,
            step_order=1,
            approver_user_id=approver.id,
            decision="approve",
            comments="Duplicate action",
            signature_attestation=True,
        )

        db.add(duplicate_action)

        with pytest.raises(IntegrityError):
            db.commit()

        db.rollback()

        saved_actions = db.scalars(
            select(ApprovalAction).where(
                ApprovalAction.request_id == approval_request.id
            )
        ).all()

        assert len(saved_actions) == 1

    finally:
        db.rollback()
        cleanup_test_organization(db, organization_id, user_ids)

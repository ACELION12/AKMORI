
import os
from uuid import uuid4
from datetime import datetime, timedelta, timezone

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models.user import User
from app.models.organization import Organization
from app.models.organization_membership import OrganizationMembership
from app.models.project import Project
from app.models.task import Task

from app.models.approval_workflow import (
    ApprovalWorkflow,
    ApprovalWorkflowStep,
)

from app.models.approval_workflow_version_config import (
    ApprovalWorkflowVersionConfig,
)

from app.models.approval_request import (
    ApprovalRequest,
    ApprovalAction,
)

from app.schemas.approval import (
    ApprovalWorkflowCreate,
    ApprovalWorkflowStepCreate,
    ApprovalWorkflowUpdate,
    ApprovalTaskConfig,
    ApprovalRequestCreate,
    ApprovalDecisionCreate,
)

from app.services.approval_service import (
    create_approval_workflow,
    update_approval_workflow,
    create_approval_request,
    decide_approval_request,
    get_decision_passport,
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

    project_ids = select(Project.id).where(
        Project.organization_id == organization_id
    )

    # 1. Delete approval action history.
    db.query(ApprovalAction).filter(
        ApprovalAction.request_id.in_(request_ids)
    ).delete(synchronize_session=False)

    # 2. Delete approval requests.
    db.query(ApprovalRequest).filter(
        ApprovalRequest.organization_id == organization_id
    ).delete(synchronize_session=False)

    # 3. Delete generated tasks.
    db.query(Task).filter(
        Task.project_id.in_(project_ids)
    ).delete(synchronize_session=False)

    # 4. Delete workflow version configurations.
    # These reference projects and users with ON DELETE RESTRICT.
    db.query(ApprovalWorkflowVersionConfig).filter(
        ApprovalWorkflowVersionConfig.workflow_id.in_(workflow_ids)
    ).delete(synchronize_session=False)

    # 5. Delete workflow steps.
    db.query(ApprovalWorkflowStep).filter(
        ApprovalWorkflowStep.workflow_id.in_(workflow_ids)
    ).delete(synchronize_session=False)

    # 6. Delete workflows.
    db.query(ApprovalWorkflow).filter(
        ApprovalWorkflow.organization_id == organization_id
    ).delete(synchronize_session=False)

    # 7. Delete projects.
    db.query(Project).filter(
        Project.organization_id == organization_id
    ).delete(synchronize_session=False)

    # 8. Delete organization memberships.
    db.query(OrganizationMembership).filter(
        OrganizationMembership.organization_id == organization_id
    ).delete(synchronize_session=False)

    # 9. Delete organization.
    db.query(Organization).filter(
        Organization.id == organization_id
    ).delete(synchronize_session=False)

    # 10. Delete test users.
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
            .where(
                ApprovalAction.request_id == approval_request.id
            )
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

        assert approval_request.resulting_task_id is None

    finally:
        db.rollback()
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


def test_final_approval_creates_task_in_database(db):
    organization, users = create_test_organization(db)

    organization_id = organization.id
    user_ids = [user.id for user in users]

    owner = users[0]
    requester = users[1]
    approver = users[2]
    task_assignee = users[3]

    try:
        # Create a project for the automatically generated task.
        project = Project(
            organization_id=organization_id,
            name="Integration Test Project",
            description="Project for automatic task creation",
            status="active",
            created_by=owner.id,
        )

        db.add(project)
        db.commit()
        db.refresh(project)

        # Configure a single-step workflow with automatic task creation.
        workflow_data = ApprovalWorkflowCreate(
            name="Automatic Task Approval",
            description="Workflow that creates a task after final approval",
            steps=[
                ApprovalWorkflowStepCreate(
                    approver_user_id=approver.id,
                    name="Manager Approval",
                )
            ],
            task_config=ApprovalTaskConfig(
                auto_create_task=True,
                project_id=project.id,
                assigned_to=task_assignee.id,
                priority="high",
                due_days=5,
            ),
        )

        workflow = create_approval_workflow(
            db,
            organization_id,
            owner.id,
            workflow_data,
        )

        assert workflow.current_version == 1

        # Confirm the configuration was persisted.
        saved_config = db.scalar(
            select(ApprovalWorkflowVersionConfig).where(
                ApprovalWorkflowVersionConfig.workflow_id == workflow.id,
                ApprovalWorkflowVersionConfig.version == 1,
            )
        )

        assert saved_config is not None
        assert saved_config.auto_create_task is True
        assert saved_config.project_id == project.id
        assert saved_config.assigned_to == task_assignee.id
        assert saved_config.priority == "high"
        assert saved_config.due_days == 5

        # Submit an approval request.
        request_data = ApprovalRequestCreate(
            workflow_id=workflow.id,
            title="Purchase New Equipment",
            description="Purchase equipment for the engineering team",
        )

        approval_request = create_approval_request(
            db,
            organization_id,
            requester.id,
            request_data,
        )

        assert approval_request.status == "pending"
        assert approval_request.resulting_task_id is None

        # Approve the request.
        decision_time = datetime.now(timezone.utc)

        decision = ApprovalDecisionCreate(
            decision="approve",
            comments="Purchase approved",
            signature_attestation=True,
        )

        approval_request = decide_approval_request(
            db,
            organization_id,
            approval_request.id,
            approver.id,
            decision,
        )

        # Verify the approval was completed.
        assert approval_request.status == "approved"
        assert approval_request.completed_at is not None
        assert approval_request.resulting_task_id is not None

        # Retrieve the actual task from PostgreSQL.
        generated_task = db.scalar(
            select(Task).where(
                Task.id == approval_request.resulting_task_id
            )
        )

        assert generated_task is not None

        # Verify the generated task's data.
        assert generated_task.project_id == project.id
        assert generated_task.title == approval_request.title
        assert generated_task.description == approval_request.description
        assert generated_task.assigned_to == task_assignee.id
        assert generated_task.created_by == approver.id
        assert generated_task.status == "todo"
        assert generated_task.priority == "high"
        assert generated_task.due_at is not None

        # Verify the due date is approximately five days after approval.
        expected_due_date = decision_time + timedelta(days=5)

        assert (
            expected_due_date - timedelta(seconds=10)
            <= generated_task.due_at
            <= expected_due_date + timedelta(seconds=10)
        )

        # Verify the approval request links to this exact task.
        assert approval_request.resulting_task_id == generated_task.id

        # Verify only one task was generated for this request.
        generated_tasks = db.scalars(
            select(Task).where(
                Task.project_id == project.id,
                Task.title == "Purchase New Equipment",
            )
        ).all()

        assert len(generated_tasks) == 1

        # Verify the Decision Passport using actual database records.
        passport = get_decision_passport(
            db=db,
            organization_id=organization_id,
            request_id=approval_request.id,
            actor_user_id=owner.id,
        )

        assert passport.request_id == approval_request.id
        assert passport.organization_id == organization_id

        assert passport.title == "Purchase New Equipment"
        assert passport.status == "approved"

        assert passport.requester.id == requester.id
        assert passport.requester.full_name == requester.full_name

        assert passport.workflow_id == workflow.id
        assert passport.workflow_version == 1
        assert passport.workflow_name == "Automatic Task Approval"

        assert len(passport.workflow_steps) == 1
        assert passport.workflow_steps[0].name == "Manager Approval"
        assert passport.workflow_steps[0].approver_user_id == approver.id

        assert len(passport.decisions) == 1
        assert passport.decisions[0].decision == "approve"
        assert passport.decisions[0].approver_user_id == approver.id
        assert passport.decisions[0].comments == "Purchase approved"
        assert passport.decisions[0].signature_attestation is True

        assert passport.task_config.auto_create_task is True
        assert passport.task_config.project_id == project.id
        assert passport.task_config.assigned_to == task_assignee.id

        assert passport.resulting_task is not None
        assert passport.resulting_task.id == generated_task.id
        assert passport.resulting_task.project_name == project.name
        assert passport.resulting_task.assignee_name == task_assignee.full_name
        assert passport.resulting_task.priority == "high"

    finally:
        db.rollback()
        cleanup_test_organization(db, organization_id, user_ids)

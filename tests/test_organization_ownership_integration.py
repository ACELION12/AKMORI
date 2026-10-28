
import os
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError
from app.models.organization import Organization
from app.models.organization_membership import OrganizationMembership
from app.models.user import User
from app.schemas.organization_membership import OrganizationOwnershipTransfer
from app.services.organization_membership_service import (
    transfer_organization_ownership,
)


load_dotenv()

TEST_DATABASE_URL = (
    f"postgresql+psycopg://{os.getenv('DB_USER')}:"
    f"{os.getenv('DB_PASSWORD')}@{os.getenv('DB_HOST')}:"
    f"{os.getenv('DB_PORT')}/akmori_test_db"
)


@pytest.fixture
def integration_db():
    """Provide a session connected only to the test database."""
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)

    if engine.url.database != "akmori_test_db":
        engine.dispose()
        pytest.fail("Integration tests must use akmori_test_db.")

    TestSession = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    db = TestSession()

    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def test_ownership_transfer_updates_both_memberships(integration_db):
    """Verify ownership transfer against real PostgreSQL."""
    db = integration_db

    suffix = uuid4().hex

    owner = User(
        full_name="Integration Owner",
        email=f"owner-{suffix}@example.test",
        hashed_password="test-hash",
        is_active=True,
    )
    new_owner = User(
        full_name="Integration New Owner",
        email=f"new-owner-{suffix}@example.test",
        hashed_password="test-hash",
        is_active=True,
    )
    organization = Organization(
        name="Integration Test Organization",
        slug=f"integration-{suffix}",
        is_active=True,
    )

    db.add_all([owner, new_owner, organization])
    db.commit()

    try:
        owner_membership = OrganizationMembership(
            organization_id=organization.id,
            user_id=owner.id,
            role="owner",
        )
        new_owner_membership = OrganizationMembership(
            organization_id=organization.id,
            user_id=new_owner.id,
            role="member",
        )
        db.add_all([owner_membership, new_owner_membership])
        db.commit()

        transfer_organization_ownership(
            db=db,
            organization_id=organization.id,
            actor_user_id=owner.id,
            transfer_data=OrganizationOwnershipTransfer(
                new_owner_user_id=new_owner.id,
            ),
        )

        db.expire_all()

        memberships = db.scalars(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization.id
            )
        ).all()

        roles_by_user = {
            membership.user_id: membership.role
            for membership in memberships
        }

        assert roles_by_user[owner.id] == "admin"
        assert roles_by_user[new_owner.id] == "owner"

    finally:
        db.rollback()
        db.query(OrganizationMembership).filter(
            OrganizationMembership.organization_id == organization.id
        ).delete(synchronize_session=False)
        db.query(Organization).filter(
            Organization.id == organization.id
        ).delete(synchronize_session=False)
        db.query(User).filter(
            User.id.in_([owner.id, new_owner.id])
        ).delete(synchronize_session=False)
        db.commit()


def test_database_rejects_second_organization_owner(integration_db):
    """Verify PostgreSQL prevents two owners in one organization."""
    db = integration_db
    suffix = uuid4().hex

    first_owner = User(
        full_name="First Integration Owner",
        email=f"first-owner-{suffix}@example.test",
        hashed_password="test-hash",
        is_active=True,
    )
    second_owner = User(
        full_name="Second Integration Owner",
        email=f"second-owner-{suffix}@example.test",
        hashed_password="test-hash",
        is_active=True,
    )
    organization = Organization(
        name="Owner Constraint Test",
        slug=f"owner-constraint-{suffix}",
        is_active=True,
    )

    db.add_all([first_owner, second_owner, organization])
    db.commit()

    try:
        existing_owner = OrganizationMembership(
            organization_id=organization.id,
            user_id=first_owner.id,
            role="owner",
        )
        db.add(existing_owner)
        db.commit()

        second_membership = OrganizationMembership(
            organization_id=organization.id,
            user_id=second_owner.id,
            role="owner",
        )
        db.add(second_membership)

        with pytest.raises(IntegrityError):
            db.commit()

        db.rollback()
        db.expire_all()

        memberships = db.scalars(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization.id
            )
        ).all()

        assert len(memberships) == 1
        assert memberships[0].user_id == first_owner.id
        assert memberships[0].role == "owner"

    finally:
        db.rollback()
        db.query(OrganizationMembership).filter(
            OrganizationMembership.organization_id == organization.id
        ).delete(synchronize_session=False)
        db.query(Organization).filter(
            Organization.id == organization.id
        ).delete(synchronize_session=False)
        db.query(User).filter(
            User.id.in_([first_owner.id, second_owner.id])
        ).delete(synchronize_session=False)
        db.commit()

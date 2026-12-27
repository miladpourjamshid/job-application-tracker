"""Add required user ownership to companies.

Revision ID: 20261227_07
Revises: 20261227_06
"""

import sqlalchemy as sa

from alembic import op

revision = "20261227_07"
down_revision = "20261227_06"
branch_labels = None
depends_on = None

LEGACY_EMAIL = "legacy@local.invalid"

users = sa.table("users", sa.column("id", sa.Integer()), sa.column("email", sa.String()))
companies = sa.table(
    "companies",
    sa.column("id", sa.Integer()),
    sa.column("user_id", sa.Integer()),
    sa.column("name", sa.String()),
    sa.column("website", sa.String()),
    sa.column("industry", sa.String()),
)
contacts = sa.table(
    "contacts",
    sa.column("id", sa.Integer()),
    sa.column("company_id", sa.Integer()),
    sa.column("name", sa.String()),
    sa.column("role", sa.String()),
    sa.column("email", sa.String()),
    sa.column("linkedin_url", sa.String()),
)
applications = sa.table(
    "job_applications",
    sa.column("id", sa.Integer()),
    sa.column("user_id", sa.Integer()),
    sa.column("company_id", sa.Integer()),
)
interviews = sa.table(
    "interviews",
    sa.column("id", sa.Integer()),
    sa.column("application_id", sa.Integer()),
    sa.column("contact_id", sa.Integer()),
)


def _default_owner(bind) -> int:
    """Return the only real user, or the disabled legacy user when ambiguous."""
    real_users = bind.execute(
        sa.select(users.c.id).where(users.c.email != LEGACY_EMAIL).limit(2)
    ).scalars().all()
    if len(real_users) == 1:
        return real_users[0]
    return bind.execute(
        sa.select(users.c.id).where(users.c.email == LEGACY_EMAIL)
    ).scalar_one()


def _company_user_ids(bind, company_id: int) -> list[int]:
    """Return every user whose applications or interviews use this company."""
    direct = sa.select(applications.c.user_id).where(
        applications.c.company_id == company_id
    )
    through_contacts = (
        sa.select(applications.c.user_id)
        .select_from(
            interviews.join(
                applications, interviews.c.application_id == applications.c.id
            ).join(contacts, interviews.c.contact_id == contacts.c.id)
        )
        .where(contacts.c.company_id == company_id)
    )
    return sorted(bind.execute(sa.union(direct, through_contacts)).scalars())


def _copy_company(bind, company, user_id: int) -> None:
    """Give a user their own copy of a previously shared company."""
    bind.execute(
        companies.insert().values(
            user_id=user_id,
            name=company.name,
            website=company.website,
            industry=company.industry,
        )
    )
    new_company_id = bind.execute(
        sa.select(sa.func.max(companies.c.id)).where(
            companies.c.user_id == user_id, companies.c.name == company.name
        )
    ).scalar_one()
    own_applications = sa.select(applications.c.id).where(
        applications.c.user_id == user_id
    )
    company_contacts = bind.execute(
        sa.select(contacts).where(contacts.c.company_id == company.id)
    ).all()
    for contact in company_contacts:
        bind.execute(
            contacts.insert().values(
                company_id=new_company_id,
                name=contact.name,
                role=contact.role,
                email=contact.email,
                linkedin_url=contact.linkedin_url,
            )
        )
        new_contact_id = bind.execute(
            sa.select(sa.func.max(contacts.c.id)).where(
                contacts.c.company_id == new_company_id
            )
        ).scalar_one()
        bind.execute(
            interviews.update()
            .where(
                interviews.c.contact_id == contact.id,
                interviews.c.application_id.in_(own_applications),
            )
            .values(contact_id=new_contact_id)
        )
    bind.execute(
        applications.update()
        .where(
            applications.c.company_id == company.id,
            applications.c.user_id == user_id,
        )
        .values(company_id=new_company_id)
    )


def upgrade() -> None:
    with op.batch_alter_table("companies") as batch_op:
        batch_op.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        batch_op.drop_constraint("uq_companies_name", type_="unique")

    bind = op.get_bind()
    for company in bind.execute(sa.select(companies)).all():
        owner_id, *other_user_ids = _company_user_ids(bind, company.id) or [
            _default_owner(bind)
        ]
        bind.execute(
            companies.update()
            .where(companies.c.id == company.id)
            .values(user_id=owner_id)
        )
        for user_id in other_user_ids:
            _copy_company(bind, company, user_id)

    with op.batch_alter_table("companies") as batch_op:
        batch_op.alter_column("user_id", existing_type=sa.Integer(), nullable=False)
        batch_op.create_foreign_key(
            "fk_companies_user_id", "users", ["user_id"], ["id"], ondelete="CASCADE"
        )
        batch_op.create_index("ix_companies_user_id", ["user_id"])
        batch_op.create_unique_constraint("uq_companies_user_id_name", ["user_id", "name"])


def downgrade() -> None:
    # Company names become globally unique again, so merge same-named companies.
    bind = op.get_bind()
    kept_ids: dict[str, int] = {}
    for company in bind.execute(sa.select(companies).order_by(companies.c.id)).all():
        kept_id = kept_ids.setdefault(company.name, company.id)
        if kept_id == company.id:
            continue
        for table in (contacts, applications):
            bind.execute(
                table.update()
                .where(table.c.company_id == company.id)
                .values(company_id=kept_id)
            )
        bind.execute(companies.delete().where(companies.c.id == company.id))

    with op.batch_alter_table("companies") as batch_op:
        batch_op.drop_constraint("uq_companies_user_id_name", type_="unique")
        batch_op.drop_index("ix_companies_user_id")
        batch_op.drop_constraint("fk_companies_user_id", type_="foreignkey")
        batch_op.drop_column("user_id")
        batch_op.create_unique_constraint("uq_companies_name", ["name"])

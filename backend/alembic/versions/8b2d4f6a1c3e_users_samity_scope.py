"""users: tenant scope (samity_id) and the superadmin role

Every admin and staff account now belongs to one samity and only sees that
samity's data. Customers get the samity of their linked member. The platform
operator is a new 'superadmin' role with no samity, who sees everything.

Revision ID: 8b2d4f6a1c3e
Revises: 7a1f3e9c2d5b
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '8b2d4f6a1c3e'
down_revision: Union[str, Sequence[str], None] = '7a1f3e9c2d5b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('samity_id', sa.Integer(), nullable=True))
    op.create_foreign_key(
        'users_samity_id_fkey', 'users', 'samities', ['samity_id'], ['id'], ondelete='RESTRICT'
    )
    op.create_index('ix_users_samity_id', 'users', ['samity_id'])

    op.drop_constraint('ck_users_role', 'users', type_='check')
    op.create_check_constraint(
        'ck_users_role', 'users', "role IN ('superadmin', 'admin', 'staff', 'customer')"
    )

    # Data: existing admin/staff join the oldest samity. With no samity at all,
    # admins become the platform superadmin and staff become customers.
    op.execute(
        "UPDATE users SET samity_id = (SELECT min(id) FROM samities) "
        "WHERE role IN ('admin', 'staff')"
    )
    op.execute("UPDATE users SET role = 'superadmin' WHERE role = 'admin' AND samity_id IS NULL")
    op.execute("UPDATE users SET role = 'customer' WHERE role = 'staff' AND samity_id IS NULL")
    # Customers take the samity of their (first) linked member.
    op.execute(
        "UPDATE users u SET samity_id = m.samity_id FROM ("
        "  SELECT DISTINCT ON (user_id) user_id, samity_id FROM members"
        "  WHERE user_id IS NOT NULL ORDER BY user_id, id"
        ") m WHERE m.user_id = u.id AND u.role = 'customer'"
    )

    op.create_check_constraint(
        'ck_users_staff_have_samity', 'users',
        "role NOT IN ('admin', 'staff') OR samity_id IS NOT NULL",
    )

    # Bylaw titles are unique per samity, not across the platform, so two
    # samities can both upload "Bylaw (English)". Shared (samity_id NULL)
    # documents still have unique titles thanks to NULLS NOT DISTINCT (PG 15+).
    op.drop_constraint('bylaw_documents_title_key', 'bylaw_documents', type_='unique')
    op.execute(
        "ALTER TABLE bylaw_documents ADD CONSTRAINT uq_bylaw_documents_samity_title "
        "UNIQUE NULLS NOT DISTINCT (samity_id, title)"
    )


def downgrade() -> None:
    op.drop_constraint('uq_bylaw_documents_samity_title', 'bylaw_documents', type_='unique')
    op.create_unique_constraint('bylaw_documents_title_key', 'bylaw_documents', ['title'])
    op.drop_constraint('ck_users_staff_have_samity', 'users', type_='check')
    op.execute("UPDATE users SET role = 'admin' WHERE role = 'superadmin'")
    op.drop_constraint('ck_users_role', 'users', type_='check')
    op.create_check_constraint('ck_users_role', 'users', "role IN ('admin', 'staff', 'customer')")
    op.drop_index('ix_users_samity_id', table_name='users')
    op.drop_constraint('users_samity_id_fkey', 'users', type_='foreignkey')
    op.drop_column('users', 'samity_id')

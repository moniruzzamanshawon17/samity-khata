"""audit_logs table; idempotency keys on transactions

Revision ID: ad4f6b8c3e5a
Revises: 9c3e5a7b2d4f
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'ad4f6b8c3e5a'
down_revision: Union[str, Sequence[str], None] = '9c3e5a7b2d4f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'audit_logs',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('samity_id', sa.Integer(), sa.ForeignKey('samities.id', ondelete='CASCADE'), nullable=True),
        sa.Column('entity', sa.String(length=40), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=True),
        sa.Column('action', sa.String(length=20), nullable=False),
        sa.Column('before', postgresql.JSONB(), nullable=True),
        sa.Column('after', postgresql.JSONB(), nullable=True),
        sa.Column('request_id', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_audit_logs_samity_created', 'audit_logs', ['samity_id', 'created_at'])
    op.create_index('ix_audit_logs_entity', 'audit_logs', ['entity', 'entity_id'])

    # A retried POST (double tap, flaky network, offline queue) with the same
    # key returns the first transaction instead of recording the money twice.
    op.add_column('transactions', sa.Column('idempotency_key', sa.String(length=100), nullable=True))
    op.create_unique_constraint(
        'uq_transactions_recorded_by_idempotency_key', 'transactions', ['recorded_by', 'idempotency_key']
    )


def downgrade() -> None:
    op.drop_constraint('uq_transactions_recorded_by_idempotency_key', 'transactions', type_='unique')
    op.drop_column('transactions', 'idempotency_key')
    op.drop_table('audit_logs')

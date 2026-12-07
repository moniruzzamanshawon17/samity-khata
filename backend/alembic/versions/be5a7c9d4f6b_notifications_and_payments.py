"""notifications (sent reminders) and payment_intents (bKash and others)

Revision ID: be5a7c9d4f6b
Revises: ad4f6b8c3e5a
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'be5a7c9d4f6b'
down_revision: Union[str, Sequence[str], None] = 'ad4f6b8c3e5a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'notifications',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('member_id', sa.Integer(), sa.ForeignKey('members.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=30), nullable=False),
        # What the reminder is about, e.g. "loan:12:2026-07-10". Unique per kind,
        # so a cron that runs twice never texts the same member twice.
        sa.Column('ref', sa.String(length=100), nullable=False),
        sa.Column('channel', sa.String(length=10), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('kind', 'ref', name='uq_notifications_kind_ref'),
    )
    op.create_index('ix_notifications_member_id', 'notifications', ['member_id'])

    op.create_table(
        'payment_intents',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('member_id', sa.Integer(), sa.ForeignKey('members.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('loan_id', sa.Integer(), sa.ForeignKey('loans.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('amount_paisa', sa.BigInteger(), nullable=False),
        sa.Column('provider', sa.String(length=20), nullable=False),
        sa.Column('provider_payment_id', sa.String(length=100), nullable=True),
        sa.Column('provider_trx_id', sa.String(length=100), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='pending'),
        sa.Column('transaction_id', sa.Integer(), sa.ForeignKey('transactions.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('amount_paisa > 0', name='ck_payment_intents_amount_positive'),
        sa.CheckConstraint(
            "status IN ('pending', 'completed', 'failed', 'cancelled')", name='ck_payment_intents_status'
        ),
        sa.UniqueConstraint('provider', 'provider_payment_id', name='uq_payment_intents_provider_payment'),
    )
    op.create_index('ix_payment_intents_member_id', 'payment_intents', ['member_id'])


def downgrade() -> None:
    op.drop_table('payment_intents')
    op.drop_table('notifications')

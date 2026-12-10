"""payment_intents: expired / refund_due / refunded states, refund notes

Revision ID: cf6b8d0e5a7c
Revises: be5a7c9d4f6b
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'cf6b8d0e5a7c'
down_revision: Union[str, Sequence[str], None] = 'be5a7c9d4f6b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD = "status IN ('pending', 'completed', 'failed', 'cancelled')"
NEW = "status IN ('pending', 'completed', 'failed', 'cancelled', 'expired', 'refund_due', 'refunded')"


def upgrade() -> None:
    op.drop_constraint('ck_payment_intents_status', 'payment_intents', type_='check')
    op.create_check_constraint('ck_payment_intents_status', 'payment_intents', NEW)
    op.add_column('payment_intents', sa.Column('note', sa.Text(), nullable=True))
    op.add_column('payment_intents', sa.Column(
        'refunded_by', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=True))
    op.add_column('payment_intents', sa.Column('refunded_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_payment_intents_status', 'payment_intents', ['status'])


def downgrade() -> None:
    op.drop_index('ix_payment_intents_status', table_name='payment_intents')
    op.drop_column('payment_intents', 'refunded_at')
    op.drop_column('payment_intents', 'refunded_by')
    op.drop_column('payment_intents', 'note')
    # Rows in the new states can't fit the old rule; fold them into the nearest old one.
    op.execute("UPDATE payment_intents SET status = 'cancelled' WHERE status = 'expired'")
    op.execute("UPDATE payment_intents SET status = 'failed' WHERE status IN ('refund_due', 'refunded')")
    op.drop_constraint('ck_payment_intents_status', 'payment_intents', type_='check')
    op.create_check_constraint('ck_payment_intents_status', 'payment_intents', OLD)

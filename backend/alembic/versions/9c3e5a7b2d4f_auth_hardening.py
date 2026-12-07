"""auth hardening: refresh tokens, password resets, disabled users, chat plans

Revision ID: 9c3e5a7b2d4f
Revises: 8b2d4f6a1c3e
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '9c3e5a7b2d4f'
down_revision: Union[str, Sequence[str], None] = '8b2d4f6a1c3e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))

    # The pricing plan sets the monthly assistant quota (README: Business model).
    op.add_column('samities', sa.Column('plan', sa.String(length=20), nullable=False, server_default='samity'))
    op.create_check_constraint('ck_samities_plan', 'samities', "plan IN ('khata', 'samity', 'branch')")

    op.create_table(
        'chat_usage',
        sa.Column('samity_id', sa.Integer(), sa.ForeignKey('samities.id', ondelete='CASCADE'), nullable=False),
        sa.Column('month', sa.Date(), nullable=False),
        sa.Column('questions', sa.Integer(), nullable=False, server_default='0'),
        sa.PrimaryKeyConstraint('samity_id', 'month'),
    )

    op.create_table(
        'refresh_tokens',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False, unique=True),
        sa.Column('family_id', sa.String(length=32), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_refresh_tokens_user_id', 'refresh_tokens', ['user_id'])
    op.create_index('ix_refresh_tokens_family_id', 'refresh_tokens', ['family_id'])

    op.create_table(
        'password_reset_tokens',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False, unique=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_password_reset_tokens_user_id', 'password_reset_tokens', ['user_id'])


def downgrade() -> None:
    op.drop_table('password_reset_tokens')
    op.drop_table('refresh_tokens')
    op.drop_table('chat_usage')
    op.drop_constraint('ck_samities_plan', 'samities', type_='check')
    op.drop_column('samities', 'plan')
    op.drop_column('users', 'is_active')

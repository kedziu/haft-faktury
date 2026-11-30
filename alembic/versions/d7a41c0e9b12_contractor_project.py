"""contractor project

Revision ID: d7a41c0e9b12
Revises: c5e38b1f2a66
Create Date: 2026-11-30 19:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'd7a41c0e9b12'
down_revision: Union[str, Sequence[str], None] = 'c5e38b1f2a66'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('contractors', schema=None) as b:
        b.add_column(sa.Column('project', sa.String(length=100), server_default='', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('contractors', schema=None) as b:
        b.drop_column('project')

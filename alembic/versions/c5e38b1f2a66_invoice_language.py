"""invoice language

Revision ID: c5e38b1f2a66
Revises: b4d27a9e1c55
Create Date: 2026-11-30 18:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c5e38b1f2a66'
down_revision: Union[str, Sequence[str], None] = 'b4d27a9e1c55'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('invoices', schema=None) as b:
        b.add_column(sa.Column('language', sa.String(length=2), server_default='pl', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('invoices', schema=None) as b:
        b.drop_column('language')

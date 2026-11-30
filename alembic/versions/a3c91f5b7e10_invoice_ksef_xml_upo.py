"""invoice ksef_xml, ksef_upo

Revision ID: a3c91f5b7e10
Revises: 7df9ed822716
Create Date: 2026-11-30 16:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a3c91f5b7e10'
down_revision: Union[str, Sequence[str], None] = '7df9ed822716'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('invoices', schema=None) as batch_op:
        batch_op.add_column(sa.Column('ksef_xml', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('ksef_upo', sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('invoices', schema=None) as batch_op:
        batch_op.drop_column('ksef_upo')
        batch_op.drop_column('ksef_xml')

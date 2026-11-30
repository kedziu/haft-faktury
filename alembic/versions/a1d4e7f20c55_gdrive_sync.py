"""status wysyłki faktury na Dysk Google

Revision ID: a1d4e7f20c55
Revises: b2e85a4d6f10
Create Date: 2026-11-30 22:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a1d4e7f20c55'
down_revision: Union[str, Sequence[str], None] = 'b2e85a4d6f10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('invoices', schema=None) as b:
        b.add_column(sa.Column('gdrive_pdf_id', sa.String(64), nullable=True))
        b.add_column(sa.Column('gdrive_synced_at', sa.DateTime(), nullable=True))
        b.add_column(sa.Column('gdrive_error', sa.Text(), server_default='', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('invoices', schema=None) as b:
        b.drop_column('gdrive_error')
        b.drop_column('gdrive_synced_at')
        b.drop_column('gdrive_pdf_id')

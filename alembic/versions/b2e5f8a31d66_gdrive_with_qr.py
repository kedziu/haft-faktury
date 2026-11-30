"""PDF na Dysku w wersji z numerem KSeF i kodem QR

Revision ID: b2e5f8a31d66
Revises: a1d4e7f20c55
Create Date: 2026-11-30 22:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b2e5f8a31d66'
down_revision: Union[str, Sequence[str], None] = 'a1d4e7f20c55'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('invoices', schema=None) as b:
        b.add_column(sa.Column('gdrive_with_qr', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('invoices', schema=None) as b:
        b.drop_column('gdrive_with_qr')
